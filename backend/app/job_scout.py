from __future__ import annotations

import argparse
import asyncio
import csv
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
from bs4 import BeautifulSoup
from pydantic import BaseModel, Field

from .job_workflow import Opening, open_queue, run_intake

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "examples" / "workflow" / "scout_config.json"

REGION_LABELS = {
    "shenzhen": "深圳优先（Shenzhen）",
    "hong_kong": "中国香港（Hong Kong）",
    "mainland_china": "中国大陆其他城市（Mainland China）",
    "australia": "澳大利亚（Australia）",
    "remote": "海外远程（Remote）",
}

FINANCE_TITLE_RE = re.compile(
    r"\b(?:quant|quantitative|trading|trader|fintech|hedge|alpha|portfolio|risk)\b|量化|金融|交易|风控",
    re.IGNORECASE,
)


class ScoutSources(BaseModel):
    greenhouse: list[str] = Field(default_factory=list)
    lever: list[str] = Field(default_factory=list)
    ashby: list[str] = Field(default_factory=list)
    remotive: bool = True
    csv_files: list[str] = Field(default_factory=list)


class ScoutConfig(BaseModel):
    level_keywords: list[str] = Field(default_factory=lambda: [
        "intern", "internship", "graduate", "new grad", "campus", "entry level",
        "junior", "2026", "2027", "应届", "校招", "实习", "毕业生", "管培",
    ])
    domain_keywords: list[str] = Field(default_factory=lambda: [
        "software", "backend", "full stack", "fullstack", "ai", "llm", "agent",
        "ml", "machine learning", "nlp", "rag", "data", "infra", "infrastructure",
        "quant", "research", "python", "golang", "c++", "typescript", "platform",
        "算法", "后端", "开发", "人工智能", "大模型", "数据", "量化", "研发", "工程",
    ])
    exclude_keywords: list[str] = Field(default_factory=lambda: [
        "staff ", "principal", "director", "vice president", "vp ", "head of",
        "senior manager", "distinguished", "总监", "资深专家",
    ])
    require_level_match: bool = True
    location_buckets: dict[str, list[str]] = Field(default_factory=lambda: {
        "shenzhen": ["shenzhen", "深圳"],
        "hong_kong": ["hong kong", "香港", "hongkong"],
        "mainland_china": [
            "beijing", "shanghai", "hangzhou", "guangzhou", "chengdu",
            "suzhou", "nanjing", "china", "北京", "上海", "杭州", "广州", "成都", "苏州", "南京",
        ],
        "australia": [
            "perth", "sydney", "melbourne", "brisbane", "canberra", "adelaide",
            "australia", "澳大利亚", "澳洲", "悉尼", "墨尔本", "珀斯",
        ],
        "remote": ["remote", "anywhere", "worldwide", "distributed", "远程"],
    })
    location_weights: dict[str, int] = Field(default_factory=lambda: {
        "shenzhen": 100,
        "hong_kong": 80,
        "mainland_china": 65,
        "australia": 55,
        "remote": 40,
    })
    max_results: int = 60
    sources: ScoutSources = Field(default_factory=ScoutSources)


class RawJob(BaseModel):
    company: str
    title: str
    location: str
    source_url: str
    apply_url: str | None = None
    description: str
    reference: str = ""
    source_name: str = ""
    posted_at: str = ""


class RankedJob(BaseModel):
    opening: Opening
    key: str
    region: str
    score: int
    matched_tags: list[str] = Field(default_factory=list)
    source_name: str = ""
    is_new: bool = True


def _strip_html(raw: str) -> str:
    text = BeautifulSoup(raw or "", "html.parser").get_text("\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _keyword_present(text: str, keyword: str) -> bool:
    kw = keyword.strip().lower()
    if not kw:
        return False
    if re.search(r"[\u4e00-\u9fff]", kw):
        return kw in text
    if kw.endswith(" "):
        return kw in text
    pattern = rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])"
    return re.search(pattern, text) is not None


def _detect_region(location: str, title: str, config: ScoutConfig) -> tuple[str, int] | None:
    haystack = f"{location} {title}".lower()
    best: tuple[str, int] | None = None
    for region, terms in config.location_buckets.items():
        if any(_keyword_present(haystack, term) for term in terms):
            weight = config.location_weights.get(region, 10)
            if best is None or weight > best[1]:
                best = (region, weight)
    return best


def _prefer_zh(region: str, title: str, description: str) -> bool:
    if region in {"shenzhen", "mainland_china"}:
        return True
    sample = f"{title} {description[:300]}"
    cjk_count = len(re.findall(r"[\u4e00-\u9fff]", sample))
    return cjk_count >= 12


def _safe_description(job: RawJob) -> str:
    desc = _strip_html(job.description)
    if len(desc) < 20:
        desc = f"{job.company} - {job.title} ({job.location}). Review the official posting for complete requirements."
    return desc[:60_000]


def evaluate_raw_job(
    job: RawJob,
    config: ScoutConfig,
    seen_keys: set[str],
) -> RankedJob | None:
    title_low = job.title.lower()
    if any(_keyword_present(title_low, kw) for kw in config.exclude_keywords):
        return None

    region_match = _detect_region(job.location, job.title, config)
    if region_match is None:
        return None
    region, region_weight = region_match

    combined = f"{job.title}\n{job.location}\n{_strip_html(job.description)[:2500]}".lower()
    level_hits = [kw for kw in config.level_keywords if _keyword_present(f"{title_low}\n{combined[:1000]}", kw)]
    if config.require_level_match and not level_hits:
        return None

    domain_hits = [kw for kw in config.domain_keywords if _keyword_present(combined, kw)]
    if not domain_hits:
        return None

    description = _safe_description(job)
    resume_language = "zh" if _prefer_zh(region, job.title, description) else "en"
    portfolio = "finance" if FINANCE_TITLE_RE.search(job.title) else "general"

    try:
        opening = Opening.model_validate({
            "company": job.company.strip()[:160] or "Unknown Company",
            "title": job.title.strip()[:160],
            "location": job.location.strip()[:120] or REGION_LABELS.get(region, region),
            "source_url": job.source_url,
            "apply_url": job.apply_url or job.source_url,
            "description": description,
            "reference": job.reference.strip()[:120],
            "prepare": False,  # Always require explicit user approval before generating resumes.
            "portfolio": portfolio,
            "resume_language": resume_language,
        })
    except Exception:
        return None

    # Score: Shenzhen/region weight dominates, then graduate/intern title match and domain hits.
    title_level_bonus = 15 if any(_keyword_present(title_low, kw) for kw in config.level_keywords) else 0
    domain_bonus = min(20, len(domain_hits) * 3)
    score = region_weight + title_level_bonus + domain_bonus
    tags = list(dict.fromkeys([*level_hits[:2], *domain_hits[:4]]))
    return RankedJob(
        opening=opening,
        key=opening.key,
        region=region,
        score=score,
        matched_tags=tags,
        source_name=job.source_name,
        is_new=opening.key not in seen_keys,
    )


async def fetch_greenhouse(client: httpx.AsyncClient, board_token: str) -> list[RawJob]:
    url = f"https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
    response = await client.get(url)
    response.raise_for_status()
    payload = response.json()
    jobs: list[RawJob] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict) or not item.get("absolute_url") or not item.get("title"):
            continue
        loc = item.get("location")
        location = loc.get("name", "") if isinstance(loc, dict) else str(loc or "")
        jobs.append(RawJob(
            company=board_token.replace("-", " ").title(),
            title=str(item["title"]),
            location=location or "Unspecified",
            source_url=str(item["absolute_url"]),
            apply_url=str(item["absolute_url"]),
            description=str(item.get("content") or ""),
            reference=str(item.get("id") or ""),
            source_name=f"greenhouse:{board_token}",
            posted_at=str(item.get("updated_at") or ""),
        ))
    return jobs


async def fetch_lever(client: httpx.AsyncClient, slug: str) -> list[RawJob]:
    url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
    response = await client.get(url)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        return []
    jobs: list[RawJob] = []
    for item in payload:
        if not isinstance(item, dict) or not item.get("hostedUrl") or not item.get("text"):
            continue
        categories = item.get("categories") if isinstance(item.get("categories"), dict) else {}
        location = str(categories.get("location") or "")
        workplace = str(item.get("workplaceType") or "")
        if workplace.lower() == "remote" and "remote" not in location.lower():
            location = f"{location} (Remote)".strip()
        desc_parts = [str(item.get("descriptionPlain") or item.get("description") or "")]
        for section in item.get("lists", []):
            if isinstance(section, dict):
                desc_parts.append(str(section.get("text") or ""))
                desc_parts.append(str(section.get("content") or ""))
        jobs.append(RawJob(
            company=slug.replace("-", " ").title(),
            title=str(item["text"]),
            location=location or "Unspecified",
            source_url=str(item["hostedUrl"]),
            apply_url=str(item.get("applyUrl") or item["hostedUrl"]),
            description="\n".join(part for part in desc_parts if part),
            reference=str(item.get("id") or ""),
            source_name=f"lever:{slug}",
        ))
    return jobs


async def fetch_ashby(client: httpx.AsyncClient, board_name: str) -> list[RawJob]:
    url = f"https://api.ashbyhq.com/posting-api/job-board/{board_name}"
    response = await client.get(url)
    response.raise_for_status()
    payload = response.json()
    jobs: list[RawJob] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict) or not item.get("jobUrl") or not item.get("title"):
            continue
        location = str(item.get("location") or "")
        if item.get("isRemote") and "remote" not in location.lower():
            location = f"{location} (Remote)".strip()
        jobs.append(RawJob(
            company=board_name.replace("-", " ").title(),
            title=str(item["title"]),
            location=location or "Unspecified",
            source_url=str(item["jobUrl"]),
            apply_url=str(item.get("applyUrl") or item["jobUrl"]),
            description=str(item.get("descriptionPlain") or item.get("descriptionHtml") or ""),
            reference=str(item.get("id") or ""),
            source_name=f"ashby:{board_name}",
            posted_at=str(item.get("publishedAt") or ""),
        ))
    return jobs


async def fetch_remotive(client: httpx.AsyncClient) -> list[RawJob]:
    url = "https://remotive.com/api/remote-jobs?category=software-dev"
    response = await client.get(url)
    response.raise_for_status()
    payload = response.json()
    jobs: list[RawJob] = []
    for item in payload.get("jobs", []):
        if not isinstance(item, dict) or not item.get("url") or not item.get("title"):
            continue
        loc = str(item.get("candidate_required_location") or "Remote")
        if "remote" not in loc.lower():
            loc = f"Remote ({loc})"
        jobs.append(RawJob(
            company=str(item.get("company_name") or "Remote Company"),
            title=str(item["title"]),
            location=loc,
            source_url=str(item["url"]),
            apply_url=str(item["url"]),
            description=str(item.get("description") or ""),
            reference=str(item.get("id") or ""),
            source_name="remotive",
            posted_at=str(item.get("publication_date") or ""),
        ))
    return jobs


_CSV_COL_ALIASES = {
    "company": ("company", "公司", "公司名称", "企业", "企业名称", "employer"),
    "title": ("title", "role", "position", "岗位", "职位", "岗位名称", "职位名称", "招聘岗位"),
    "location": ("location", "city", "地点", "城市", "工作地点", "工作城市", "base"),
    "source_url": ("source_url", "url", "link", "apply_url", "链接", "投递链接", "官网链接", "招聘链接", "网申链接"),
    "description": ("description", "jd", "requirements", "岗位描述", "职位描述", "任职要求", "岗位要求", "备注", "详情"),
    "reference": ("reference", "job_id", "id", "编号", "岗位编号"),
}


def load_csv_jobs(path: Path) -> list[RawJob]:
    """Import jobs exported as CSV from Feishu Bitable / Excel / Notion."""
    if not path.is_file():
        return []
    jobs: list[RawJob] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            return []
        header_map: dict[str, str] = {}
        lowered = {name.strip().lower(): name for name in reader.fieldnames if name}
        for canonical, aliases in _CSV_COL_ALIASES.items():
            for alias in aliases:
                if alias.lower() in lowered:
                    header_map[canonical] = lowered[alias.lower()]
                    break
        for idx, row in enumerate(reader, 1):
            company = (row.get(header_map.get("company", ""), "") or "").strip()
            title = (row.get(header_map.get("title", ""), "") or "").strip()
            location = (row.get(header_map.get("location", ""), "") or "").strip() or "深圳"
            source_url = (row.get(header_map.get("source_url", ""), "") or "").strip()
            description = (row.get(header_map.get("description", ""), "") or "").strip()
            reference = (row.get(header_map.get("reference", ""), "") or "").strip() or f"csv-{idx}"
            if not company or not title or not source_url.startswith(("http://", "https://")):
                continue
            jobs.append(RawJob(
                company=company,
                title=title,
                location=location,
                source_url=source_url,
                apply_url=source_url,
                description=description,
                reference=reference,
                source_name=f"csv:{path.name}",
            ))
    return jobs


async def collect_raw_jobs(config: ScoutConfig, base_dir: Path | None = None) -> tuple[list[RawJob], list[str]]:
    raw_jobs: list[RawJob] = []
    warnings: list[str] = []

    for csv_entry in config.sources.csv_files:
        csv_path = Path(csv_entry)
        if not csv_path.is_absolute() and base_dir is not None:
            csv_path = (base_dir / csv_path).resolve()
        loaded = load_csv_jobs(csv_path)
        raw_jobs.extend(loaded)

    headers = {
        "User-Agent": "CareerForge-JobScout/1.0 (+https://github.com/KOBE24MAN/careerforge)",
        "Accept": "application/json",
    }
    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=headers) as client:
        tasks: list[tuple[str, Any]] = []
        for token in config.sources.greenhouse:
            tasks.append((f"greenhouse:{token}", fetch_greenhouse(client, token)))
        for slug in config.sources.lever:
            tasks.append((f"lever:{slug}", fetch_lever(client, slug)))
        for board in config.sources.ashby:
            tasks.append((f"ashby:{board}", fetch_ashby(client, board)))
        if config.sources.remotive:
            tasks.append(("remotive", fetch_remotive(client)))

        results = await asyncio.gather(*(coro for _, coro in tasks), return_exceptions=True)
        for (label, _), outcome in zip(tasks, results, strict=True):
            if isinstance(outcome, Exception):
                warnings.append(f"{label}: {outcome.__class__.__name__}")
            else:
                raw_jobs.extend(outcome)

    return raw_jobs, warnings


def load_seen_state(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except (OSError, ValueError):
        pass
    return {}


def save_seen_state(path: Path, seen: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(seen, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def rank_and_dedupe(
    raw_jobs: list[RawJob],
    config: ScoutConfig,
    seen_keys: set[str],
) -> list[RankedJob]:
    by_key: dict[str, RankedJob] = {}
    for raw in raw_jobs:
        ranked = evaluate_raw_job(raw, config, seen_keys)
        if ranked is None:
            continue
        existing = by_key.get(ranked.key)
        if existing is None or ranked.score > existing.score:
            by_key[ranked.key] = ranked
    ordered = sorted(
        by_key.values(),
        key=lambda item: (not item.is_new, -item.score, item.opening.company.lower(), item.opening.title.lower()),
    )
    return ordered[: config.max_results]


def render_daily_report(
    ranked: list[RankedJob],
    run_date: str,
    warnings: list[str],
) -> str:
    new_jobs = [item for item in ranked if item.is_new]
    lines = [
        f"# 每日岗位搜寻日报（{run_date}）",
        "",
        f"- **本次筛选结果**：共 {len(ranked)} 个匹配岗位，其中 **新增 {len(new_jobs)} 个**（所有岗位默认 `prepare: false`，经你确认后才会生成简历）",
        "- **排序策略**：深圳优先 > 香港 > 大陆其他城市 > 澳大利亚 > 远程 | 应届/校招/实习 | **0 LLM Token 消耗**",
        "",
    ]

    if not ranked:
        lines.extend([
            "> 今日未发现符合筛选条件的公开岗位。可以在 `examples/workflow/scout_config.json` 中补充更多目标公司或导入飞书多维表格 CSV。",
            "",
        ])
    else:
        grouped: dict[str, list[RankedJob]] = {}
        for item in ranked:
            grouped.setdefault(item.region, []).append(item)

        region_order = ["shenzhen", "hong_kong", "mainland_china", "australia", "remote"]
        for region in region_order:
            items = grouped.get(region, [])
            if not items:
                continue
            lines.append(f"## {REGION_LABELS.get(region, region)}（{len(items)}）")
            lines.append("")
            for item in items:
                badge = "🆕 NEW" if item.is_new else "已见过"
                tags = " / ".join(item.matched_tags) if item.matched_tags else "-"
                lang = "中文" if item.opening.resume_language == "zh" else "EN"
                lines.append(
                    f"- [ ] `{item.key}` **{item.opening.company} — {item.opening.title}** "
                    f"({item.opening.location}) · {badge} · {lang} · 标签: `{tags}` · "
                    f"[查看官网]({item.opening.source_url})"
                )
            lines.append("")

        sample_ids = ",".join(item.key for item in (new_jobs or ranked)[:3])
        lines.extend([
            "## 如何批准并生成简历（人工确认后再执行）",
            "",
            "挑出你想投递的岗位 ID（例如上面每行开头的 12 位代码），在本机执行：",
            "",
            "```bash",
            f"cd backend && python -m app.job_scout approve --openings ../.local/scout/openings.json --ids {sample_ids} --run-intake --root ../.local/workflow --date {run_date}",
            "```",
            "",
            "（如果只改标记不立即生成，去掉 `--run-intake` 即可。）",
            "",
        ])

    if warnings:
        lines.extend([
            "<details>",
            f"<summary>本次跳过或失败的外部源（{len(warnings)} 个）</summary>",
            "",
            *[f"- `{warning}`" for warning in warnings],
            "",
            "</details>",
            "",
        ])
    return "\n".join(lines)


async def run_scout(
    config_path: Path,
    out_dir: Path,
    run_date: str,
    *,
    seen_path: Path | None = None,
    extra_csv: Path | None = None,
) -> dict[str, Any]:
    config = ScoutConfig.model_validate_json(config_path.read_text(encoding="utf-8-sig"))
    if extra_csv is not None:
        config.sources.csv_files.append(str(extra_csv))

    state_file = seen_path or (out_dir / "seen.json")
    seen = load_seen_state(state_file)
    raw_jobs, warnings = await collect_raw_jobs(config, base_dir=config_path.parent)
    ranked = rank_and_dedupe(raw_jobs, config, set(seen))

    out_dir.mkdir(parents=True, exist_ok=True)
    openings_payload = [item.opening.model_dump(mode="json") for item in ranked]
    openings_path = out_dir / "openings.json"
    openings_path.write_text(
        json.dumps(openings_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    report_text = render_daily_report(ranked, run_date, warnings)
    report_path = out_dir / "daily_report.md"
    report_path.write_text(report_text, encoding="utf-8")

    for item in ranked:
        seen.setdefault(item.key, run_date)
    save_seen_state(state_file, seen)

    summary = {
        "date": run_date,
        "raw_fetched": len(raw_jobs),
        "matched": len(ranked),
        "new": sum(1 for item in ranked if item.is_new),
        "shenzhen": sum(1 for item in ranked if item.region == "shenzhen"),
        "warnings": len(warnings),
        "openings_path": str(openings_path),
        "report_path": str(report_path),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return summary


def approve_openings(
    openings_path: Path,
    approved_ids: set[str],
    *,
    output_path: Path | None = None,
) -> tuple[list[Opening], int]:
    raw = json.loads(openings_path.read_text(encoding="utf-8-sig"))
    if not isinstance(raw, list):
        raise ValueError("openings.json must contain a JSON array.")
    openings = [Opening.model_validate(item) for item in raw]
    matched = 0
    updated: list[Opening] = []
    for opening in openings:
        if opening.key in approved_ids:
            updated.append(opening.model_copy(update={"prepare": True}))
            matched += 1
        else:
            updated.append(opening)
    target = output_path or openings_path
    target.write_text(
        json.dumps([item.model_dump(mode="json") for item in updated], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return updated, matched


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Zero-token daily job scout for CareerForge (human approval required before resume generation)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    run_cmd = sub.add_parser("run", help="Fetch public job listings, rank by Shenzhen-first priority, and write daily report")
    run_cmd.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to scout_config.json")
    run_cmd.add_argument("--out", type=Path, required=True, help="Output directory for openings.json and daily_report.md")
    run_cmd.add_argument("--seen", type=Path, default=None, help="Optional path to seen.json state file")
    run_cmd.add_argument("--csv", type=Path, default=None, help="Optional CSV exported from Feishu Bitable / Excel")
    run_cmd.add_argument(
        "--date",
        default=datetime.now(UTC).date().isoformat(),
        help="Run date YYYY-MM-DD",
    )

    approve_cmd = sub.add_parser("approve", help="Approve specific job IDs for resume generation")
    approve_cmd.add_argument("--openings", type=Path, required=True, help="Path to scouted openings.json")
    approve_cmd.add_argument("--ids", required=True, help="Comma-separated 12-char job IDs from daily_report.md")
    approve_cmd.add_argument("--out", type=Path, default=None, help="Optional output path (defaults to updating in place)")
    approve_cmd.add_argument("--run-intake", action="store_true", help="Immediately run CareerForge batch resume generation")
    approve_cmd.add_argument("--root", type=Path, default=None, help="Private workflow root (required with --run-intake)")
    approve_cmd.add_argument("--date", default=date.today().isoformat(), help="Intake date YYYY-MM-DD")

    args = parser.parse_args()
    if args.command == "run":
        summary = asyncio.run(
            run_scout(
                args.config.resolve(),
                args.out.resolve(),
                args.date,
                seen_path=args.seen.resolve() if args.seen else None,
                extra_csv=args.csv.resolve() if args.csv else None,
            )
        )
        print(json.dumps(summary, ensure_ascii=False))
        return

    ids = {token.strip() for token in args.ids.split(",") if token.strip()}
    if not ids:
        raise ValueError("Provide at least one job ID to approve.")
    updated, matched = approve_openings(args.openings.resolve(), ids, output_path=args.out.resolve() if args.out else None)
    if matched == 0:
        raise ValueError("None of the specified job IDs matched openings.json.")
    print(f"Approved {matched} opening(s) for resume generation.")
    if args.run_intake:
        if args.root is None:
            raise ValueError("--root is required when --run-intake is set.")
        root = args.root.resolve()
        with open_queue(root) as db:
            summary = asyncio.run(run_intake(db, root, updated, args.date, None))
        print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
