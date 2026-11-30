import asyncio
import json
from pathlib import Path
import sqlite3
import time
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from app import job_workflow as workflow, latex
from app.careerforge import generate_application
from app.models import CandidateInput, JobInput, ProviderConfig


@pytest.fixture
def inputs(tmp_path):
    workflow.initialize_workflow(tmp_path)
    profile = workflow.load_profile(tmp_path, [])
    openings = workflow.read_openings(tmp_path / "intake" / "sample.json")
    return tmp_path, profile, openings


def save_profile(root, profile):
    (root / "candidate.json").write_text(profile.model_dump_json(), encoding="utf-8")


def ready_builder(calls):
    async def prepare(root, profile, opening):
        calls.append(opening.key)
        directory = root / "resumes" / opening.key / str(len(calls))
        directory.mkdir(parents=True)
        for filename in ("main.pdf", "main.tex", "overleaf.zip", "evidence.json"):
            (directory / filename).write_bytes(b"demo")
        return "ready", directory.relative_to(root).as_posix(), ""
    return prepare


def test_duplicate_fact_ids_rejected(inputs):
    _, profile, _ = inputs
    candidate = profile.candidate.model_dump()
    candidate["facts"].append(candidate["facts"][0])
    with pytest.raises(ValidationError, match="unique"):
        CandidateInput.model_validate(candidate)


@pytest.mark.asyncio
async def test_unverified_skill_never_enters_summary_or_skills(inputs):
    _, profile, _ = inputs
    candidate = profile.candidate.model_dump()
    candidate["facts"].append({"fact_id": "UNVERIFIED", "claim": "Managed Kubernetes production clusters.", "verified": False})
    result = await generate_application(
        ProviderConfig(provider="offline"), CandidateInput.model_validate(candidate),
        JobInput(company="Example", title="Engineer", description="Build Python services. Kubernetes experience is required."),
    )
    assert "kubernetes" not in result["resume"]["summary"].lower()
    assert all("kubernetes" not in skill.lower() for skill in result["resume"]["skills"])


@pytest.mark.parametrize("change", ["section", "required", "skill", "finance_duplicate"])
def test_profile_rejects_invalid_references(inputs, change):
    _, profile, _ = inputs
    raw = profile.model_dump()
    if change == "section":
        raw["projects"][0]["fact_ids"].append("UNKNOWN")
    elif change == "required":
        raw["projects"][0]["required_fact_ids"] = ["F4"]
    elif change == "skill":
        raw["skills"]["Unknown"] = ["UNKNOWN"]
    else:
        raw["finance_facts"][0]["fact_id"] = "F1"
    with pytest.raises(ValidationError):
        workflow.Profile.model_validate(raw)


def test_init_refuses_overwrite_and_validation_has_no_side_effects(inputs):
    root, profile, openings = inputs
    before = (root / "candidate.json").read_bytes()
    with pytest.raises(ValueError, match="overwrite"):
        workflow.initialize_workflow(root)
    workflow.load_profile(root, openings)
    assert (root / "candidate.json").read_bytes() == before
    assert not (root / "queue.sqlite3").exists()
    assert not (root / "resumes").exists()


def test_job_identity_ignores_url_tracking_and_hong_kong_spelling(inputs):
    _, _, openings = inputs
    alternate = openings[0].model_copy(update={
        "source_url": "https://example.com/job?tracking=new", "location": "香港 Hong Kong SAR",
    })
    assert alternate.key == openings[0].key


@pytest.mark.asyncio
async def test_unchanged_intake_reuses_and_changed_profile_or_jd_rebuilds(inputs, monkeypatch):
    root, profile, openings = inputs
    calls = []
    monkeypatch.setattr(workflow, "prepare_resume", ready_builder(calls))
    with workflow.open_queue(root) as db:
        assert (await workflow.run_intake(db, root, [openings[0], openings[0]], "2026-11-30", None))["duplicates"] == 1
        assert (await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None))["reused"] == 1
        profile.candidate.facts[0].claim += " Documented the design."
        save_profile(root, profile)
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        changed = openings[0].model_copy(update={"description": openings[0].description + " Add monitoring."})
        await workflow.run_intake(db, root, [changed], "2026-11-30", None)
        await workflow.run_intake(db, root, [changed], "2026-11-30", changed.key)
    assert len(calls) == 4


@pytest.mark.asyncio
async def test_missing_artifact_is_rebuilt(inputs, monkeypatch):
    root, _, openings = inputs
    calls = []
    monkeypatch.setattr(workflow, "prepare_resume", ready_builder(calls))
    with workflow.open_queue(root) as db:
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        artifact = db.execute("SELECT artifact FROM openings").fetchone()[0]
        (root / artifact / "main.pdf").unlink()
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
    assert len(calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["exception", "needs_pdf"])
@pytest.mark.parametrize("change_profile", [False, True])
async def test_failed_refresh_keeps_previous_pdf_and_retries(inputs, monkeypatch, failure, change_profile):
    root, profile, openings = inputs
    monkeypatch.setattr(workflow, "prepare_resume", ready_builder([]))
    with workflow.open_queue(root) as db:
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        previous = dict(db.execute("SELECT * FROM openings").fetchone())
        if change_profile:
            profile.candidate.facts[0].claim += " Added input checks."
            save_profile(root, profile)
        calls = []

        async def failed(*args):
            calls.append(True)
            if failure == "exception":
                raise RuntimeError("sensitive detail must not enter report")
            return "needs_pdf", "new/source", "Compiler unavailable"

        monkeypatch.setattr(workflow, "prepare_resume", failed)
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", openings[0].key)
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        current = dict(db.execute("SELECT * FROM openings").fetchone())
        assert current["status"] == "ready"
        assert current["artifact"] == previous["artifact"]
        assert current["input_hash"] == ""
        assert "sensitive detail" not in current["note"]
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_compile_releases_write_lock_and_human_outcome_wins(inputs, monkeypatch):
    root, _, openings = inputs

    async def human_submits(root, profile, opening):
        with sqlite3.connect(root / "queue.sqlite3", timeout=0.2) as other:
            other.execute("UPDATE openings SET status = 'submitted', note = 'Receipt ABC'")
        return "ready", "discarded/version", ""

    monkeypatch.setattr(workflow, "prepare_resume", human_submits)
    with workflow.open_queue(root) as db:
        summary = await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        row = db.execute("SELECT * FROM openings").fetchone()
        assert row["status"] == "submitted"
        assert row["note"] == "Receipt ABC"
        assert summary["superseded"] == 1


@pytest.mark.asyncio
async def test_overlapping_intakes_compile_once(inputs, monkeypatch):
    root, _, openings = inputs
    started, release = asyncio.Event(), asyncio.Event()
    calls = []
    builder = ready_builder(calls)

    async def slow(*args):
        started.set()
        await release.wait()
        return await builder(*args)

    monkeypatch.setattr(workflow, "prepare_resume", slow)
    with workflow.open_queue(root) as first, workflow.open_queue(root) as second:
        task = asyncio.create_task(workflow.run_intake(first, root, [openings[0]], "2026-11-30", None))
        await asyncio.wait_for(started.wait(), timeout=2)
        try:
            summary = await workflow.run_intake(second, root, [openings[0]], "2026-11-30", None)
            assert summary["in_progress"] == 1
        finally:
            release.set()
            await task
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_terminal_record_needs_no_profile_and_preserves_snapshot(inputs, monkeypatch):
    root, _, openings = inputs
    monkeypatch.setattr(workflow, "prepare_resume", ready_builder([]))
    with workflow.open_queue(root) as db:
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        old_job = db.execute("SELECT job FROM openings").fetchone()[0]
        db.execute("UPDATE openings SET status = 'submitted'")
        db.commit()
        (root / "candidate.json").unlink()
        changed = openings[0].model_copy(update={"description": "A changed job description with different requirements."})
        summary = await workflow.run_intake(db, root, [changed], "2026-11-29", changed.key)
        row = db.execute("SELECT * FROM openings").fetchone()
        assert row["job"] == old_job
        assert row["last_seen"] == "2026-11-30"
        assert summary["terminal"] == 1


@pytest.mark.asyncio
async def test_invalid_portfolio_fails_before_queue_changes(inputs):
    root, profile, openings = inputs
    profile.finance_projects = []
    save_profile(root, profile)
    with workflow.open_queue(root) as db:
        with pytest.raises(ValueError, match="finance"):
            await workflow.run_intake(db, root, openings, "2026-11-30", None)
        assert db.execute("SELECT COUNT(*) FROM openings").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_real_offline_preparation_without_tex_has_zip_and_all_finance_projects(inputs):
    root, profile, openings = inputs
    status, artifact, _ = await workflow.prepare_resume(root, profile, openings[1])
    directory = root / artifact
    assert status == "needs_pdf"
    assert not (directory / "main.pdf").exists()
    evidence = json.loads((directory / "evidence.json").read_text(encoding="utf-8"))
    assert evidence["resume_fact_ids"] == ["Q1", "Q2", "Q3"]
    assert evidence["resume_language"] == "zh"
    with ZipFile(directory / "overleaf.zip") as bundle:
        source = bundle.read("main.tex").decode()
        assert "ctexart" in source
        assert "\\cvsection{专业概述}" not in source
        assert "\\cvsection{项目经历}" in source
        for name in ("Filing Evidence Lab", "Quant Research Lab", "Strategy Replay Lab"):
            assert name in source


@pytest.mark.asyncio
async def test_offline_preparation_verifies_one_page(inputs, monkeypatch):
    root, profile, openings = inputs

    def compile_one_page(directory):
        pdf = directory / "main.pdf"
        pdf.write_bytes(b"mock PDF")
        (directory / "main.log").write_text("Output written on main.pdf (1 page, 100 bytes).")
        return pdf, None

    monkeypatch.setattr(latex, "_compile", compile_one_page)
    status, artifact, _ = await workflow.prepare_resume(root, profile, openings[0])
    assert status == "ready"
    assert workflow.has_ready_artifacts(root, artifact)


def test_existing_queue_migrates_without_losing_data(tmp_path):
    with sqlite3.connect(tmp_path / "queue.sqlite3") as db:
        db.execute("""CREATE TABLE openings (id TEXT PRIMARY KEY, job TEXT NOT NULL,
                   first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, status TEXT NOT NULL,
                   artifact TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '')""")
        db.execute("INSERT INTO openings VALUES ('old', '{}', '2026-11-01', '2026-11-01', 'submitted', '', 'Receipt')")
    with workflow.open_queue(tmp_path) as db:
        row = db.execute("SELECT * FROM openings").fetchone()
        assert row["status"] == "submitted"
        assert row["note"] == "Receipt"
        assert row["input_hash"] == ""
        assert row["generation_token"] == ""


@pytest.mark.asyncio
async def test_interrupted_generation_lease_expires(inputs, monkeypatch):
    root, _, openings = inputs
    calls = []
    monkeypatch.setattr(workflow, "prepare_resume", ready_builder(calls))
    with workflow.open_queue(root) as db:
        await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None)
        db.execute("""UPDATE openings SET status = 'error', generation_token = 'abandoned',
                   generation_started_at = ?""", (time.time() - workflow.GENERATION_LEASE_SECONDS - 1,))
        db.commit()
        assert (await workflow.run_intake(db, root, [openings[0]], "2026-11-30", None))["ready"] == 1
    assert len(calls) == 2
