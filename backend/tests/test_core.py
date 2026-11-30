import base64
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pytest
from bs4 import BeautifulSoup
from PIL import Image

from app import latex
from app.careerforge import _map_requirements, _validate_llm_pack
from app.latex import _write_avatar, render_resume, validate_latex
from app.llm import chat
from app.models import ProviderConfig
from app.scraper import _extract_embedded_job, _fetch_meituan_job, deterministic_parse


def test_jd_parser_extracts_ai_keywords():
    parsed = deterministic_parse(
        "You must have experience with Python and FastAPI. Build production RAG pipelines and LLM agents. "
        "Knowledge of Docker and evaluation is preferred."
    )
    assert parsed["requirements"]
    assert "python" in parsed["keywords"]
    assert "rag" in parsed["keywords"]


def test_deepseek_defaults_to_current_flash_model():
    assert ProviderConfig(provider="deepseek").model == "deepseek-v4-flash"


@pytest.mark.asyncio
async def test_deepseek_json_empty_content_retries_once(monkeypatch):
    payloads = []

    class FakeResponse:
        status_code = 200
        text = ""

        def __init__(self, content):
            self.content = content

        def json(self):
            return {"choices": [{"message": {"content": self.content}}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def post(self, _url, *, headers, json):
            payloads.append(json.copy())
            return FakeResponse("" if len(payloads) == 1 else '{"ok": true}')

    monkeypatch.setattr("app.llm.httpx.AsyncClient", lambda **_: FakeClient())
    result = await chat(
        ProviderConfig(provider="deepseek", api_key="test-only"),
        [{"role": "user", "content": "Return JSON."}],
        json_mode=True,
    )
    assert result == '{"ok": true}'
    assert len(payloads) == 2
    assert payloads[0]["thinking"] == {"type": "disabled"}
    assert payloads[1]["temperature"] == 0


def test_chinese_jd_parser_splits_numbered_requirements():
    parsed = deterministic_parse(
        "岗位职责\n1、参与分布式系统模块开发与单元测试。\n"
        "2、建设日志分析与自动化测试工具。\n任职要求\n"
        "1、本科及以上学历，软件工程相关专业。\n2、熟悉 Linux，掌握 C++、Go 或 Java。"
    )
    assert len(parsed["requirements"]) >= 2
    assert "分布式系统" in parsed["keywords"]
    assert "linux" in parsed["keywords"]


@pytest.mark.asyncio
async def test_meituan_dynamic_page_adapter_uses_public_detail_api():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/official/job/getJobDetail"
        assert b"4683779720" in request.content
        return httpx.Response(200, json={
            "status": 1,
            "message": "成功",
            "data": {
                "name": "后台软件开发实习生",
                "cityList": [{"name": "深圳市"}],
                "departmentIntro": "自动驾驶配送技术团队。",
                "jobDuty": "参与分布式系统开发、单元测试与代码审查。",
                "jobRequirement": "熟悉 Linux，掌握 C++、Go 或 Java 中至少一种语言。",
                "precedence": "有 AI 软件开发经验优先。",
                "highLight": "参与真实车云系统工程实践。",
            },
        })

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await _fetch_meituan_job(
            client,
            "https://hr.meituan.com/web/position/detail?jobUnionId=4683779720&highlightType=campus",
        )
    assert result["company"] == "美团"
    assert result["title"] == "后台软件开发实习生"
    assert "任职要求" in result["description"]
    assert result["source"] == "meituan_public_api"


def test_generic_jobposting_json_ld_is_extracted():
    soup = BeautifulSoup(
        """<html><script type="application/ld+json">{
          "@context": "https://schema.org", "@type": "JobPosting",
          "title": "Graduate AI Engineer",
          "description": "Build production AI agents and retrieval services for customer workflows.",
          "qualifications": "Software engineering degree; Python and API development experience required.",
          "hiringOrganization": {"@type": "Organization", "name": "Example Technology"}
        }</script></html>""",
        "html.parser",
    )
    result = _extract_embedded_job(soup)
    assert result is not None
    assert result["source"] == "json_ld"
    assert result["company"] == "Example Technology"
    assert result["title"] == "Graduate AI Engineer"
    assert "Python" in result["description"]


def test_requirement_mapping_marks_evidence_and_gaps():
    jd = {"requirements": [
        {"requirement_id": "R1", "text": "Build Python FastAPI services", "keywords": ["python", "fastapi"]},
        {"requirement_id": "R2", "text": "Administer Kubernetes clusters", "keywords": ["kubernetes"]},
    ]}
    facts = [{"fact_id": "F1", "claim": "Built a Python FastAPI service", "verified": True}]
    mappings = _map_requirements(jd, facts)
    assert mappings[0]["fact_ids"] == ["F1"]
    assert mappings[1]["coverage"] == "gap"


def test_critic_rejects_invented_metric():
    facts = [{"fact_id": "F1", "claim": "Built a Python API", "verified": True}]
    mappings = [{"requirement_id": "R1", "requirement": "Python", "fact_ids": ["F1"], "coverage": "strong"}]
    raw = {"patches": [{
        "field": "Project", "before": "Built a Python API", "after": "Built a Python API with 99% accuracy",
        "supporting_fact_ids": ["F1"], "requirement_ids": ["R1"],
    }]}
    assert _validate_llm_pack(raw, facts, mappings)["patches"] == []


def test_latex_rejects_shell_escape():
    with pytest.raises(ValueError):
        validate_latex(r"\documentclass{article}\begin{document}\immediate\write18{whoami}\end{document}")


def test_latex_allows_includegraphics_but_rejects_file_include():
    validate_latex(r"\documentclass{article}\begin{document}\includegraphics{avatar.png}\end{document}")
    with pytest.raises(ValueError):
        validate_latex(r"\documentclass{article}\begin{document}\include{secrets}\end{document}")


def test_resume_template_renders_escaped_candidate_data():
    source = render_resume(
        {"name": "A & B", "email": "a@example.com", "phone": "", "location": "Perth"},
        {"company": "Acme", "title": "Engineer"},
        {
            "summary": "Python & RAG", "education": [],
            "experience": [{"title": "Engineer", "organization": "Lab", "dates": "2026", "bullets": ["Built API_1"]}],
            "projects": [], "skills": ["Python"],
        },
    )
    assert r"A \& B" in source
    assert r"API\_1" in source
    assert r"\href{mailto:a@example.com}{a@example.com}" in source


@pytest.mark.parametrize("fallback_pages", [1, 2])
def test_single_page_resume_uses_compact_source_and_withholds_overflow(tmp_path, monkeypatch, fallback_pages):
    expanded = r"\documentclass[a4paper]{article}\begin{document}Full layout\end{document}"
    compact = expanded.replace("Full layout", "Compact layout")

    def compile_with_page_count(directory):
        source = (directory / "main.tex").read_text(encoding="utf-8")
        pages = fallback_pages if source == compact else 2
        (directory / "main.log").write_text(f"Output written on main.xdv ({pages} pages, 100 bytes).")
        pdf = directory / "main.pdf"
        pdf.touch()
        return pdf, None

    monkeypatch.setattr(latex, "_compile", compile_with_page_count)
    artifacts = latex.create_artifacts(expanded, "Candidate", artifact_root=tmp_path, single_page_fallbacks=[compact])
    directory = tmp_path / artifacts["artifact_id"]
    assert artifacts["source_index"] == 1
    assert ("pdf_url" in artifacts) == (fallback_pages == 1)
    assert (directory / "main.pdf").exists() == (fallback_pages == 1)
    with ZipFile(directory / "overleaf.zip") as bundle:
        assert bundle.read("main.tex").decode() == compact


def test_chinese_resume_template_uses_ctex_big_tech_layout():
    source = render_resume(
        {"name": "周同学", "email": "zhou@example.com", "phone": "13800000000", "location": "深圳"},
        {"company": "美团", "title": "后台软件开发实习生"},
        {
            "summary": "软件工程硕士，具备 AI & 后端开发实践。",
            "education": [{"institution": "西澳大学", "degree": "软件工程硕士", "dates": "2024-2026"}],
            "experience": [{"title": "工程实践", "organization": "个人项目", "dates": "2026", "bullets": ["构建 RAG_Agent"]}],
            "projects": [],
            "skills": ["Python", "FastAPI"],
        },
        "zh",
    )
    assert "ctexart" in source
    assert "专业概述" in source
    assert "教育背景" in source
    assert r"AI \& 后端" in source
    assert r"RAG\_Agent" in source


def test_chinese_template_and_artifact_avatar(tmp_path):
    buffer = BytesIO()
    Image.new("RGB", (240, 320), (232, 236, 241)).save(buffer, format="JPEG")
    data_url = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    output = _write_avatar(data_url, tmp_path)
    assert output == tmp_path / "avatar.png"
    with Image.open(output) as saved:
        assert saved.format == "PNG"
        assert saved.size == (240, 320)

    source = render_resume(
        {"name": "周同学", "email": "", "phone": "", "location": "", "avatar_data_url": data_url},
        {"company": "示例科技", "title": "开发工程师"},
        {"summary": "软件工程硕士。", "education": [], "experience": [], "projects": [], "skills": []},
        "zh",
    )
    assert "avatar.png" in source
    assert "includegraphics" in source


def test_avatar_rejects_too_small_image(tmp_path):
    buffer = BytesIO()
    Image.new("RGB", (64, 64), "white").save(buffer, format="PNG")
    data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
    with pytest.raises(ValueError, match="120 x 120"):
        _write_avatar(data_url, tmp_path)
