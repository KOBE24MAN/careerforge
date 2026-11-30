from __future__ import annotations

import argparse
import asyncio
from collections import Counter
from contextlib import closing
from datetime import date
from hashlib import sha256
import json
from os.path import relpath
from pathlib import Path
import shutil
import sqlite3
from tempfile import NamedTemporaryFile
import time
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, HttpUrl, ValidationError, model_validator

from .careerforge import generate_application
from .latex import TEMPLATE_DIR, create_artifacts, render_resume
from .models import CandidateInput, Fact, JobInput, ProviderConfig, ResumeLanguage


GENERATION_LEASE_SECONDS = 15 * 60


class Opening(JobInput):
    source_url: HttpUrl
    apply_url: HttpUrl | None = None
    location: str = Field(min_length=1, max_length=120)
    reference: str = ""
    visa: Literal["sponsored", "support_unspecified", "not_stated", "no_sponsorship"] = "not_stated"
    visa_evidence: str = ""
    eligibility_note: str = ""
    prepare: bool = False
    portfolio: Literal["general", "finance"] = "general"
    resume_language: ResumeLanguage = "en"

    @property
    def key(self) -> str:
        def normalize(value: str) -> str:
            return "".join(char for char in value.casefold() if char.isalnum())

        location = normalize(self.location)
        if "hongkong" in location or "香港" in location:
            location = "hongkong"
        identity = [normalize(self.company), normalize(self.reference or self.title), location]
        return sha256("|".join(identity).encode()).hexdigest()[:12]


class Section(BaseModel):
    name: str = Field(min_length=1)
    title: str = ""
    dates: str = ""
    fact_ids: list[str] = Field(min_length=1)
    required_fact_ids: list[str] = Field(default_factory=list, max_length=2)

    @model_validator(mode="after")
    def validate_references(self) -> Section:
        if len(self.fact_ids) != len(set(self.fact_ids)):
            raise ValueError("Section fact IDs must be unique.")
        if not set(self.required_fact_ids).issubset(self.fact_ids):
            raise ValueError("Required fact IDs must belong to their section.")
        return self


class Profile(BaseModel):
    candidate: CandidateInput
    experience: list[Section]
    projects: list[Section]
    skills: dict[str, list[str]]
    finance_facts: list[Fact] = Field(default_factory=list)
    finance_projects: list[Section] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_ledger(self) -> Profile:
        general = {fact.fact_id: fact for fact in self.candidate.facts}
        finance = {fact.fact_id: fact for fact in self.finance_facts}
        if len(finance) != len(self.finance_facts) or general.keys() & finance.keys():
            raise ValueError("General and finance fact IDs must be unique.")
        for sections, facts in ((self.experience + self.projects, general),
                                (self.finance_projects, general | finance)):
            for section in sections:
                if not set(section.fact_ids).issubset(facts):
                    raise ValueError("A section references an unknown fact ID.")
                if any(not facts[fact_id].verified for fact_id in section.required_fact_ids):
                    raise ValueError("Required section facts must be verified.")
        if any(not set(ids).issubset(general | finance) for ids in self.skills.values()):
            raise ValueError("A skill references an unknown fact ID.")
        return self

    def for_opening(self, opening: Opening) -> Profile:
        if opening.portfolio == "general":
            return self
        if not self.finance_projects:
            raise ValueError("The finance portfolio has no project descriptions.")
        candidate = CandidateInput.model_validate({
            **self.candidate.model_dump(), "facts": self.candidate.facts + self.finance_facts,
        })
        return self.model_copy(update={"candidate": candidate, "projects": self.finance_projects})


def input_fingerprint(profile: Profile, opening: Opening) -> str:
    """Invalidate reusable output when evidence, JD, language, code or templates change."""
    effective = profile.for_opening(opening)
    payload = {
        "candidate": effective.candidate.model_dump(),
        "experience": [section.model_dump() for section in effective.experience],
        "projects": [section.model_dump() for section in effective.projects],
        "skills": effective.skills,
        "job": {key: getattr(opening, key) for key in
                ("company", "title", "description", "portfolio", "resume_language")},
    }
    digest = sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode())
    for path in sorted(Path(__file__).parent.glob("*.py")) + sorted(TEMPLATE_DIR.glob("*.j2")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


STATUS = {
    "review": "待核对岗位",
    "ready": "待审核简历",
    "error": "生成待重试",
    "needs_pdf": "待编译 PDF",
    "submitted": "已投递",
    "skipped": "已跳过",
}
VISA = {
    "sponsored": "明确提供签证担保",
    "support_unspecified": "提及人才计划或签证协助，具体条件待核对",
    "not_stated": "招聘页未注明",
    "no_sponsorship": "明确不提供签证担保",
}


def resume_for_opening(
    profile: Profile, opening: Opening, result: dict, *, projects: int, bullets: int, compact: bool = False
) -> dict:
    weights: Counter[str] = Counter()
    for match in result["mappings"]:
        weights.update({fact_id: 2 if match["coverage"] == "strong" else 1 for fact_id in match["fact_ids"]})
    claims = {fact.fact_id: fact.claim for fact in profile.candidate.facts if fact.verified}
    selected: set[str] = set()

    def select(sections: list[Section], limit: int):
        ranked = sorted(sections, key=lambda item: sum(weights[fact_id] for fact_id in item.fact_ids), reverse=True)
        for section in ranked[:limit]:
            ids = [fact_id for fact_id in section.fact_ids if fact_id in claims and fact_id not in selected]
            ids = sorted(ids, key=lambda fact_id: (fact_id in section.required_fact_ids, weights[fact_id]), reverse=True)[:bullets]
            if ids:
                selected.update(ids)
                punctuation = "。" if opening.resume_language == "zh" else "."
                yield section, [claims[fact_id].rstrip(".。") + punctuation for fact_id in ids]

    experience = [
        {"organization": section.name, "title": section.title, "dates": section.dates, "bullets": bullets}
        for section, bullets in select(profile.experience, 2)
    ]
    relevant_projects = [section for section in profile.projects if any(weights[fact_id] for fact_id in section.fact_ids)]
    additional_projects = [section for section in profile.projects if section not in relevant_projects]
    project_sections = (
        profile.projects if opening.portfolio == "finance"
        else relevant_projects + additional_projects[:max(0, 2 - len(relevant_projects))]
    )
    selected_projects = [
        {"name": section.name, "technologies": [], "bullets": bullets}
        for section, bullets in select(project_sections, projects)
    ]
    skills = [skill for skill, fact_ids in profile.skills.items() if selected.intersection(fact_ids)]
    return {
        "target_role": opening.title,
        "summary": "",
        "education": result["resume"]["education"],
        "experience": experience,
        "projects": selected_projects,
        "skills": skills,
        "selected_fact_ids": sorted(selected),
        "compact": compact,
    }


async def prepare_resume(root: Path, profile: Profile, opening: Opening) -> tuple[str, str, str]:
    profile = profile.for_opening(opening)
    job = JobInput(company=opening.company, title=opening.title, url=str(opening.source_url), description=opening.description)
    result = await generate_application(
        ProviderConfig(provider="offline"), profile.candidate, job, opening.resume_language,
    )
    project_limit = max(3, len(profile.projects)) if opening.portfolio == "finance" else 3
    layouts = [
        resume_for_opening(profile, opening, result, projects=project_limit, bullets=3),
        resume_for_opening(profile, opening, result, projects=project_limit, bullets=2, compact=True),
    ]
    if opening.portfolio == "general":
        layouts.append(resume_for_opening(profile, opening, result, projects=2, bullets=2, compact=True))
    candidate = profile.candidate.model_dump()
    job_data = job.model_dump()
    artifacts = create_artifacts(
        render_resume(candidate, job_data, layouts[0], opening.resume_language),
        profile.candidate.name,
        avatar_data_url=profile.candidate.avatar_data_url if opening.resume_language == "zh" else "",
        artifact_root=root / "resumes" / opening.key,
        single_page_fallbacks=(render_resume(candidate, job_data, resume, opening.resume_language) for resume in layouts[1:]),
    )
    resume = layouts[artifacts["source_index"]]
    directory = root / "resumes" / opening.key / artifacts["artifact_id"]
    audit = {
        "resume_fact_ids": resume["selected_fact_ids"],
        "requirement_mappings": result["mappings"],
        "unmatched_requirements": result["gaps"],
        "resume_language": opening.resume_language,
    }
    (directory / "evidence.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    if artifacts.get("pdf_url"):
        return "ready", directory.relative_to(root).as_posix(), ""
    return "needs_pdf", directory.relative_to(root).as_posix(), artifacts.get("compile_warning") or ""


def open_queue(root: Path) -> sqlite3.Connection:
    root.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(root / "queue.sqlite3", timeout=90)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""
        CREATE TABLE IF NOT EXISTS openings (
            id TEXT PRIMARY KEY,
            job TEXT NOT NULL,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            status TEXT NOT NULL,
            artifact TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT ''
        )
    """)
    with db:
        db.execute("BEGIN IMMEDIATE")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(openings)")}
        for column, definition in {
            "input_hash": "TEXT NOT NULL DEFAULT ''",
            "generation_token": "TEXT NOT NULL DEFAULT ''",
            "generation_started_at": "REAL NOT NULL DEFAULT 0",
        }.items():
            if column not in columns:
                db.execute(f"ALTER TABLE openings ADD COLUMN {column} {definition}")
    return db


def load_profile(root: Path, openings: list[Opening]) -> Profile:
    profile = Profile.model_validate_json((root / "candidate.json").read_text(encoding="utf-8-sig"))
    for opening in openings:
        effective = profile.for_opening(opening)
        if not any(fact.verified for fact in effective.candidate.facts):
            raise ValueError("Each selected portfolio needs at least one verified fact.")
        sections = effective.experience + effective.projects
        if not any(fact.verified and any(fact.fact_id in section.fact_ids for section in sections)
                   for fact in effective.candidate.facts):
            raise ValueError("No verified fact belongs to a resume section.")
    return profile


def has_ready_artifacts(root: Path, artifact: str) -> bool:
    directory = (root / artifact).resolve()
    if root.resolve() not in directory.parents:
        return False
    return all((directory / filename).is_file()
               for filename in ("main.pdf", "main.tex", "overleaf.zip", "evidence.json"))


async def run_intake(
    db: sqlite3.Connection, root: Path, openings: list[Opening], day: str, refresh: str | None
) -> Counter[str]:
    selected = []
    for opening in openings:
        row = db.execute("SELECT status FROM openings WHERE id = ?", (opening.key,)).fetchone()
        if opening.prepare and (row is None or row["status"] not in {"submitted", "skipped"}):
            selected.append(opening)
    # Validate every selected portfolio before changing queue rows or creating output.
    profile = load_profile(root, selected) if selected else None
    summary: Counter[str] = Counter()
    seen: set[str] = set()
    for opening in openings:
        if opening.key in seen:
            summary["duplicates"] += 1
            continue
        seen.add(opening.key)
        fingerprint = input_fingerprint(profile, opening) if opening in selected and profile else ""
        token = ""
        with db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM openings WHERE id = ?", (opening.key,)).fetchone()
            status, artifact, note = (row["status"], row["artifact"], row["note"]) if row else ("review", "", "")
            terminal = status in {"submitted", "skipped"}
            active = bool(row and row["generation_token"] and
                          time.time() - row["generation_started_at"] < GENERATION_LEASE_SECONDS)
            reusable = status == "ready" and has_ready_artifacts(root, artifact)
            rebuild = not reusable or row["input_hash"] != fingerprint or opening.key == refresh
            if opening.prepare and not terminal and not active and rebuild:
                token = uuid4().hex
            # Active generation owns the job snapshot until it finishes or its lease expires.
            job = row["job"] if row and (terminal or active) else opening.model_dump_json()
            db.execute("""
                INSERT INTO openings(id, job, first_seen, last_seen, status, artifact, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET job=excluded.job,
                    first_seen=MIN(openings.first_seen, excluded.first_seen),
                    last_seen=MAX(openings.last_seen, excluded.last_seen),
                    status=excluded.status, artifact=excluded.artifact, note=excluded.note
            """, (opening.key, job, day, day, status, artifact, note))
            if token:
                db.execute("UPDATE openings SET generation_token = ?, generation_started_at = ? WHERE id = ?",
                           (token, time.time(), opening.key))
        if not token:
            summary["terminal" if terminal else "in_progress" if active else "reused" if reusable else "review"] += 1
            continue
        # Compilation can take minutes. No SQLite write transaction is held here.
        try:
            new_status, new_artifact, new_note = await prepare_resume(root, profile, opening)
            if new_status != "ready" and reusable:
                status = "ready"
                note = f"新版本待编译，当前链接仍指向上次生成的 PDF。{new_note}"
            else:
                status, artifact, note = new_status, new_artifact, new_note
        except (OSError, ValueError, RuntimeError) as exc:
            new_status = "error"
            status = "ready" if reusable else "error"
            note = f"生成失败（{type(exc).__name__}），请检查候选人资料及本地编译环境。"
        with db:
            updated = db.execute("""
                UPDATE openings SET status = ?, artifact = ?, note = ?, input_hash = ?,
                    generation_token = '', generation_started_at = 0
                WHERE id = ? AND generation_token = ? AND status NOT IN ('submitted', 'skipped')
            """, (status, artifact, note, fingerprint if new_status == "ready" else "",
                  opening.key, token))
        summary[new_status if updated.rowcount else "superseded"] += 1
    return summary


def write_markdown(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temporary:
        temporary.write("\n".join(lines) + "\n")
    scratch = Path(temporary.name)
    try:
        scratch.replace(path)
    finally:
        scratch.unlink(missing_ok=True)


def write_report(db: sqlite3.Connection, root: Path, path: Path, day: str | None = None) -> None:
    if day is None:
        rows = db.execute("SELECT * FROM openings ORDER BY last_seen DESC, rowid").fetchall()
        lines = ["# 岗位投递进度", ""]
    else:
        rows = db.execute("SELECT * FROM openings WHERE first_seen = ? ORDER BY rowid", (day,)).fetchall()
        lines = [f"# 岗位日报 · {day}", ""]
    lines.append(f"共 {len(rows)} 个岗位。")
    for row in rows:
        opening = Opening.model_validate_json(row["job"])
        lines.extend([
            "", f"## {opening.company} · {opening.title}", "",
            f"- {STATUS[row['status']]} · `{row['id']}` · {opening.location}",
            f"- {VISA[opening.visa]}。{opening.visa_evidence}",
            f"- [岗位来源]({opening.source_url})",
        ])
        if opening.apply_url:
            lines.append(f"- [申请入口]({opening.apply_url})")
        if opening.eligibility_note:
            lines.append(f"- {opening.eligibility_note}")
        if row["artifact"]:
            directory = root / row["artifact"]
            relative_dir = Path(relpath(directory, path.parent)).as_posix()
            links = [f"[Overleaf ZIP]({relative_dir}/overleaf.zip)"]
            if (directory / "main.pdf").exists():
                links.insert(0, f"[简历 PDF]({relative_dir}/main.pdf)")
            if (directory / "evidence.json").exists():
                links.append(f"[JD 关键词初筛与所选经历]({relative_dir}/evidence.json)")
            lines.append("- " + " · ".join(links))
        if row["note"]:
            lines.append(f"- {' '.join(row['note'].split())[:300]}")
    write_markdown(path, lines)


def read_openings(path: Path) -> list[Opening]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, list):
        raise ValueError("The intake JSON must contain a list of openings.")
    return [Opening.model_validate(item) for item in raw]


def initialize_workflow(root: Path) -> None:
    examples = Path(__file__).resolve().parents[2] / "examples" / "workflow"
    destinations = {root / "candidate.json": examples / "candidate.json",
                    root / "intake" / "sample.json": examples / "openings.json"}
    if any(path.exists() for path in destinations):
        raise ValueError("Initialization would overwrite existing files. Choose an empty workflow root.")
    for destination, source in destinations.items():
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare CareerForge resumes and track job applications locally.")
    parser.add_argument("--root", type=Path, required=True, help="Private job workflow directory")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="Copy a fictional profile and sample openings into a private directory")
    validate = commands.add_parser("validate", help="Validate profile and optional intake without generating files")
    validate.add_argument("--jobs", type=Path)
    intake = commands.add_parser("intake", help="Import a JSON list of researched openings")
    intake.add_argument("jobs", type=Path)
    intake.add_argument("--date", type=date.fromisoformat, required=True)
    intake.add_argument("--refresh", metavar="ID", help="Rebuild a selected, unsubmitted resume")
    mark = commands.add_parser("mark", help="Record an application outcome")
    mark.add_argument("id")
    mark.add_argument("status", choices=["submitted", "skipped"])
    mark.add_argument("--note", required=True)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.command in {"init", "validate"}:
        try:
            if args.command == "init":
                initialize_workflow(root)
                print(f"Fictional demo initialized at {root}. Replace sample evidence before personal use.")
            else:
                openings = read_openings(args.jobs) if args.jobs else []
                profile = load_profile(root, [opening for opening in openings if opening.prepare])
                print(f"Validated {len(profile.candidate.facts)} general facts and {len(openings)} openings.")
        except (OSError, ValueError) as exc:
            kind = f"{exc.error_count()} validation error(s)" if isinstance(exc, ValidationError) else type(exc).__name__
            parser.error(f"{kind}: check profile references, selected portfolios and input paths.")
        return
    summary: Counter[str] = Counter()
    with closing(open_queue(root)) as db:
        if args.command == "intake":
            try:
                openings = read_openings(args.jobs)
            except (OSError, ValueError):
                parser.error("Invalid intake JSON: check the list, required job fields and input path.")
            day = args.date.isoformat()
            if args.refresh and not any(opening.key == args.refresh and opening.prepare for opening in openings):
                parser.error("The refresh ID must refer to a selected opening in the intake file.")
            try:
                summary = asyncio.run(run_intake(db, root, openings, day, args.refresh))
            except (OSError, ValueError):
                parser.error("Invalid candidate profile: check fact references, selected portfolios and input path.")
            with db:
                db.execute("BEGIN IMMEDIATE")
                write_report(db, root, root / "daily" / f"{day}.md", day)
        else:
            with db:
                row = db.execute("SELECT first_seen FROM openings WHERE id = ?", (args.id,)).fetchone()
                if row is None or not args.note.strip():
                    parser.error("Provide a known opening ID and a non-empty outcome note.")
                db.execute("""UPDATE openings SET status = ?, note = ?, generation_token = '',
                           generation_started_at = 0 WHERE id = ?""", (args.status, args.note, args.id))
                write_report(db, root, root / "daily" / f"{row['first_seen']}.md", row["first_seen"])
        with db:
            db.execute("BEGIN IMMEDIATE")
            write_report(db, root, root / "queue.md")
    print(root / "queue.md")
    if summary:
        print(json.dumps(dict(summary), sort_keys=True))
    if summary["error"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
