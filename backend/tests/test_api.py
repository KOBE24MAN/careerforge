from fastapi.testclient import TestClient

from app.main import app


def test_cors_accepts_loopback_dev_ports_and_rejects_external_origins():
    with TestClient(app) as client:
        accepted = client.options("/api/provider/test", headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,x-local-debug",
        })
        rejected = client.options("/api/provider/test", headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "POST",
        })
    assert accepted.status_code == 200
    assert accepted.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert rejected.status_code == 400


def test_offline_generate_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("CAREERFORGE_DB_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        response = client.post("/api/generate", json={
            "provider": {"provider": "offline", "model": "offline"},
            "candidate": {
                "name": "Candidate", "school": "UWA", "degree": "Master", "major": "Software Engineering",
                "graduation": "2026", "facts": [
                    {"fact_id": "F1", "claim": "Built a Python FastAPI RAG service", "verified": True},
                    {"fact_id": "F2", "claim": "Implemented deterministic evaluation tests", "verified": True},
                ],
            },
            "job": {
                "company": "Acme", "title": "Graduate AI Engineer",
                "description": "Build Python FastAPI RAG services. Evaluation and testing experience is required.",
            },
        })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["patches"]
    assert data["latex_source"].startswith("\\documentclass")
    assert data["zip_url"].endswith("overleaf.zip")
    assert all(patch["fact_ids"] for patch in data["patches"])


def test_chinese_resume_generate_end_to_end():
    with TestClient(app) as client:
        response = client.post("/api/generate", json={
            "provider": {"provider": "offline", "model": "offline"},
            "resume_language": "zh",
            "candidate": {
                "name": "周同学",
                "school": "西澳大学",
                "degree": "软件工程硕士",
                "major": "软件工程",
                "graduation": "2026",
                "facts": [
                    {"fact_id": "F1", "claim": "使用 Python 和 FastAPI 构建 RAG 服务", "verified": True},
                    {"fact_id": "F2", "claim": "实现日志分析与自动化测试工具", "verified": True},
                ],
            },
            "job": {
                "company": "美团",
                "title": "后台软件开发实习生",
                "description": "岗位职责：参与分布式系统开发与单元测试。任职要求：熟悉 Linux，具备软件工程基础。",
            },
        })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["resume_language"] == "zh"
    assert "ctexart" in data["latex_source"]
    assert "专业概述" in data["latex_source"]
    assert data["resume"]["summary"].startswith("软件工程硕士")
    assert data["interview_questions"][0]["category"] in {"技术深挖", "能力缺口"}


def test_compile_endpoint_rejects_unsafe_latex():
    with TestClient(app) as client:
        response = client.post("/api/compile", json={
            "latex_source": r"\documentclass{article}\usepackage{listings}\begin{document}\lstinputlisting{/etc/passwd}\end{document}",
            "candidate_name": "Candidate",
        })
    assert response.status_code == 422


def test_generate_endpoint_accepts_preparsed_jd():
    with TestClient(app) as client:
        response = client.post("/api/generate", json={
            "provider": {"provider": "offline", "model": "offline"},
            "candidate": {
                "name": "Candidate",
                "degree": "BSc",
                "major": "Information",
                "facts": [
                    {"fact_id": "FACT-a1b2c3", "claim": "Built a Python FastAPI service.", "verified": True},
                ],
            },
            "job": {
                "company": "Acme",
                "title": "Backend Engineer",
                "description": "Experience with Python and FastAPI backend services is required.",
            },
            "parsed_jd": {
                "summary": "Backend role",
                "requirements": [
                    {"requirement_id": "R1", "text": "Python and FastAPI", "priority": "must", "keywords": ["python", "fastapi"]}
                ],
                "responsibilities": [],
                "keywords": ["python", "fastapi"],
            },
        })
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["critic_rejected"] == 0
    assert "BSc in Information" in data["resume"]["summary"]
    assert any(step["node"] == "JD parser" and step["status"] == "reused" for step in data["trace"])
