import json

import httpx
import pytest

from app import job_scout as scout


def test_shenzhen_ranks_above_hong_kong_australia_and_remote():
    config = scout.ScoutConfig()
    raw_jobs = [
        scout.RawJob(
            company="RemoteCorp",
            title="Graduate Software Engineer (Python)",
            location="Remote",
            source_url="https://example.com/remote-1",
            description="Graduate backend role working with Python and LLM evaluation services.",
            reference="r1",
        ),
        scout.RawJob(
            company="AusTech",
            title="Graduate AI Engineer",
            location="Sydney, Australia",
            source_url="https://example.com/au-1",
            description="Graduate AI engineering role using Python and FastAPI.",
            reference="a1",
        ),
        scout.RawJob(
            company="HKQuant",
            title="Quantitative Research Intern",
            location="Hong Kong",
            source_url="https://example.com/hk-1",
            description="Internship building quantitative research and Python data pipelines.",
            reference="h1",
        ),
        scout.RawJob(
            company="SZLab",
            title="AI Infra 实习生",
            location="深圳",
            source_url="https://example.com/sz-1",
            description="深圳校招实习，负责大模型评测与后端服务开发，要求熟悉 Python。",
            reference="s1",
        ),
        scout.RawJob(
            company="SeniorOnly",
            title="Principal AI Architect",
            location="Shenzhen",
            source_url="https://example.com/sr-1",
            description="Principal role leading architecture across multiple organizations.",
            reference="sr1",
        ),
    ]
    ranked = scout.rank_and_dedupe(raw_jobs, config, seen_keys=set())
    assert [item.region for item in ranked] == ["shenzhen", "hong_kong", "australia", "remote"]
    assert all(item.opening.prepare is False for item in ranked)
    assert ranked[0].opening.resume_language == "zh"
    assert ranked[1].opening.portfolio == "finance"
    assert ranked[2].opening.resume_language == "en"


def test_feishu_csv_import_and_approval_flow(tmp_path):
    csv_file = tmp_path / "feishu_export.csv"
    csv_file.write_text(
        "公司名称,岗位名称,工作城市,投递链接,岗位描述\n"
        "示例深圳科技,2026届后端开发校招,深圳,https://jobs.example.com/sz-backend,负责 Python 和分布式后端服务开发，面向应届毕业生。\n"
        "示例香港科技,Graduate AI Engineer,Hong Kong,https://jobs.example.com/hk-ai,Build Python RAG agents for graduate intake.\n",
        encoding="utf-8-sig",
    )
    loaded = scout.load_csv_jobs(csv_file)
    assert len(loaded) == 2

    config = scout.ScoutConfig()
    ranked = scout.rank_and_dedupe(loaded, config, seen_keys=set())
    assert len(ranked) == 2
    assert ranked[0].region == "shenzhen"
    assert all(item.opening.prepare is False for item in ranked)

    openings_path = tmp_path / "openings.json"
    openings_path.write_text(
        json.dumps([item.opening.model_dump(mode="json") for item in ranked], ensure_ascii=False),
        encoding="utf-8",
    )
    updated, matched = scout.approve_openings(openings_path, {ranked[0].key})
    assert matched == 1
    assert updated[0].prepare is True
    assert updated[1].prepare is False


@pytest.mark.asyncio
async def test_greenhouse_lever_ashby_and_remotive_fetchers():
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "boards-api.greenhouse.io" in url:
            return httpx.Response(200, json={
                "jobs": [{
                    "id": 101,
                    "title": "Software Engineer Intern",
                    "location": {"name": "Shenzhen, China"},
                    "absolute_url": "https://boards.greenhouse.io/acme/jobs/101",
                    "content": "<p>Build Python backend APIs.</p>",
                }]
            })
        if "api.lever.co" in url:
            return httpx.Response(200, json=[{
                "id": "lev-1",
                "text": "Graduate Backend Engineer",
                "categories": {"location": "Hong Kong"},
                "hostedUrl": "https://jobs.lever.co/acme/lev-1",
                "descriptionPlain": "Python backend development for new grads.",
            }])
        if "api.ashbyhq.com" in url:
            return httpx.Response(200, json={
                "jobs": [{
                    "id": "ash-1",
                    "title": "AI Research Intern",
                    "location": "Sydney, Australia",
                    "jobUrl": "https://jobs.ashbyhq.com/acme/ash-1",
                    "descriptionPlain": "LLM evaluation and Python tooling.",
                }]
            })
        if "remotive.com" in url:
            return httpx.Response(200, json={
                "jobs": [{
                    "id": 999,
                    "company_name": "RemoteAI",
                    "title": "Junior Python AI Engineer",
                    "candidate_required_location": "Worldwide",
                    "url": "https://remotive.com/remote-jobs/999",
                    "description": "<p>Junior role working on RAG agents.</p>",
                }]
            })
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gh = await scout.fetch_greenhouse(client, "acme")
        lv = await scout.fetch_lever(client, "acme")
        ab = await scout.fetch_ashby(client, "acme")
        rm = await scout.fetch_remotive(client)

    assert len(gh) == 1 and gh[0].location == "Shenzhen, China"
    assert len(lv) == 1 and lv[0].location == "Hong Kong"
    assert len(ab) == 1 and ab[0].location == "Sydney, Australia"
    assert len(rm) == 1 and "Remote" in rm[0].location


@pytest.mark.asyncio
async def test_run_scout_writes_report_and_tracks_seen_across_runs(tmp_path, monkeypatch):
    cfg = tmp_path / "scout_config.json"
    cfg.write_text(json.dumps({"sources": {"remotive": False}}), encoding="utf-8")

    csv_file = tmp_path / "jobs.csv"
    csv_file.write_text(
        "公司,岗位,地点,链接,岗位描述\n"
        "深圳AI公司,大模型应用实习生,深圳,https://example.com/sz-llm,深圳应届实习，Python 和 RAG 开发。\n",
        encoding="utf-8",
    )

    out_dir = tmp_path / "out"
    first = await scout.run_scout(cfg, out_dir, "2026-11-30", extra_csv=csv_file)
    assert first["matched"] == 1
    assert first["new"] == 1
    assert first["shenzhen"] == 1
    report = (out_dir / "daily_report.md").read_text(encoding="utf-8")
    assert "深圳优先" in report
    assert "🆕 NEW" in report
    assert "app.job_scout approve" in report

    second = await scout.run_scout(cfg, out_dir, "2026-12-01", extra_csv=csv_file)
    assert second["matched"] == 1
    assert second["new"] == 0
    html_report = (out_dir / "daily_report.html").read_text(encoding="utf-8")
    assert "CareerForge 每日岗位日报" in html_report
    assert "大模型应用实习生" in html_report
    assert "Salary" in html_report


def test_salary_extraction_and_double_escaped_html_jd_summary():
    assert scout.extract_salary("Compensation range is $135,000 - $155,000 USD annually.") == "$135,000 - $155,000 USD"
    assert scout.extract_salary("Intern pay: $57/hr to $61/hr depending on level.") == "$57/hr - $61/hr"
    assert scout.extract_salary("深圳后端校招，薪资 25k-40k*16薪。") == "25k-40k*16薪"
    assert scout.extract_salary("Competitive compensation package.") == "未注明"
    assert scout.extract_salary("This is a 10-12 weeks internship program in Sydney.") == "未注明"

    raw_html = (
        "&lt;p&gt;About the Position&lt;/p&gt;"
        "&lt;p&gt;As a Software Engineer Intern, you will build low-latency Python and C++ systems.&lt;/p&gt;"
        "&lt;p&gt;You will collaborate with researchers on LLM evaluation pipelines.&lt;/p&gt;"
    )
    summary = scout.summarize_jd(raw_html)
    assert "<p>" not in summary
    assert "Python and C++ systems" in summary


@pytest.mark.asyncio
async def test_feishu_bitable_url_parser_and_api_fetcher():
    url = "https://example.feishu.cn/base/V24sbhVkCaJyhJs2zLWcQJNrnec?table=tblMKWxJGIPhcDbw&view=vew08VThHa"
    assert scout.parse_feishu_bitable_url(url) == (
        "V24sbhVkCaJyhJs2zLWcQJNrnec",
        "tblMKWxJGIPhcDbw",
        "vew08VThHa",
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/tenant_access_token/internal"):
            return httpx.Response(200, json={"code": 0, "tenant_access_token": "t-demo"})
        if "/bitable/v1/apps/V24sbhVkCaJyhJs2zLWcQJNrnec/tables/tblMKWxJGIPhcDbw/records" in request.url.path:
            assert request.headers["Authorization"] == "Bearer t-demo"
            assert request.url.params.get("view_id") == "vew08VThHa"
            return httpx.Response(200, json={
                "code": 0,
                "data": {
                    "has_more": False,
                    "items": [{
                        "fields": {
                            "公司名称": [{"text": "深圳大模型科技"}],
                            "岗位名称": "2026届 AI Infra 工程师",
                            "工作城市": "深圳",
                            "薪资": "30k-45k",
                            "投递链接": {"link": "https://jobs.example.com/sz-ai", "text": "网申入口"},
                            "岗位描述": "负责大模型推理与评测基础设施开发，要求熟悉 Python 和 Linux。",
                        }
                    }],
                },
            })
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        jobs = await scout.fetch_feishu_bitable(client, url, "cli_demo", "secret_demo")
    assert len(jobs) == 1
    assert jobs[0].company == "深圳大模型科技"
    assert jobs[0].location == "深圳"
    assert jobs[0].salary == "30k-45k"
    assert jobs[0].source_url == "https://jobs.example.com/sz-ai"
