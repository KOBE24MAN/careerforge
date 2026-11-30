from __future__ import annotations

import argparse
import asyncio
import csv
import html
import json
import os
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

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

COMPANY_DISPLAY_NAMES = {
    "imc": "IMC",
    "janestreet": "Jane Street",
    "openai": "OpenAI",
    "gitlab": "GitLab",
    "airwallex": "Airwallex",
    "canva": "Canva",
    "databricks": "Databricks",
    "stripe": "Stripe",
    "cloudflare": "Cloudflare",
    "citadel": "Citadel",
    "anthropic": "Anthropic",
    "figma": "Figma",
    "palantir": "Palantir",
    "notion": "Notion",
    "perplexity": "Perplexity",
}

FINANCE_TITLE_RE = re.compile(
    r"\b(?:quant|quantitative|trading|trader|fintech|hedge|alpha|portfolio|risk)\b|量化|金融|交易|风控",
    re.IGNORECASE,
)

SALARY_RE = re.compile(
    r"(?:"
    r"(?:US|AU|HK|SG|CN|RMB|USD|AUD|HKD)?\s*[\$¥￥£€]\s*\d[\d,]*(?:\.\d+)?\s*[kK万]?"
    r"(?:\s*[-–—~to]+\s*(?:(?:US|AU|HK|SG|CN|RMB|USD|AUD|HKD)?\s*[\$¥￥£€]\s*)?\d[\d,]*(?:\.\d+)?\s*[kK万]?)?"
    r"(?:\s*(?:USD|AUD|HKD|CNY|RMB|per\s+(?:year|annum|month|hour)|/\s*(?:yr|year|month|mo|hr|hour|年|月|天)))?"
    r"|\b\d{1,3}\s*[kK]\s*[-–—~]\s*\d{1,3}\s*[kK](?:\s*[×x*]\s*\d{2}薪?)?"
    r"|\d+(?:\.\d+)?\s*[-–—~]\s*\d+(?:\.\d+)?\s*(?:万|[wW](?![A-Za-z]))(?:/年|/月|年薪)?"
    r"|\d{3,4}\s*[-–—~]\s*\d{3,4}\s*(?:元)?/[天日]"
    r")",
    re.IGNORECASE,
)


class ScoutSources(BaseModel):
    greenhouse: list[str] = Field(default_factory=list)
    lever: list[str] = Field(default_factory=list)
    ashby: list[str] = Field(default_factory=list)
    remotive: bool = True
    csv_files: list[str] = Field(default_factory=list)
    feishu_bitable_url: str = ""


class ScoutConfig(BaseModel):
    level_keywords: list[str] = Field(default_factory=lambda: [
        "intern", "internship", "graduate", "new grad", "campus", "entry level",
        "early career", "emerging talent", "junior", "2026", "2027",
        "应届", "校招", "实习", "毕业生", "管培",
    ])
    title_domain_keywords: list[str] = Field(default_factory=lambda: [
        "software", "engineer", "developer", "backend", "frontend", "full stack", "fullstack",
        "ai", "llm", "agent", "ml", "machine learning", "deep learning", "nlp", "rag",
        "data", "infra", "infrastructure", "quant", "quantitative", "research", "scientist",
        "python", "golang", "c++", "linux", "platform", "systems", "trading", "devops", "sre",
        "算法", "后端", "前端", "开发", "人工智能", "大模型", "数据", "量化", "研发", "工程", "测试", "架构",
    ])
    domain_keywords: list[str] = Field(default_factory=lambda: [
        "software", "backend", "full stack", "fullstack", "ai", "llm", "agent",
        "ml", "machine learning", "nlp", "rag", "data", "infra", "infrastructure",
        "quant", "research", "python", "golang", "c++", "typescript", "platform",
        "linux", "systems", "distributed",
        "算法", "后端", "开发", "人工智能", "大模型", "数据", "量化", "研发", "工程",
    ])
    exclude_keywords: list[str] = Field(default_factory=lambda: [
        "staff ", "principal", "director", "vice president", "vp ", "head of",
        "senior manager", "distinguished", "recruiter", "talent operations",
        "talent acquisition", "product design", "designer", "account associate",
        "enablement", "geotechnical", "power generation", "electrical",
        "connect with us", "interest form", "fellowship", "sales and trading",
        "总监", "资深专家", "招聘专员",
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
    salary: str = ""
    reference: str = ""
    source_name: str = ""
    posted_at: str = ""


class RankedJob(BaseModel):
    opening: Opening
    key: str
    region: str
    score: int
    salary: str = "未注明"
    jd_summary: str = ""
    matched_tags: list[str] = Field(default_factory=list)
    source_name: str = ""
    is_new: bool = True


def _display_company(slug_or_name: str) -> str:
    cleaned = slug_or_name.strip()
    mapped = COMPANY_DISPLAY_NAMES.get(cleaned.lower())
    if mapped:
        return mapped
    return cleaned.replace("-", " ").title() if cleaned.islower() else cleaned


def _strip_html(raw: str) -> str:
    # Greenhouse often double-escapes HTML entities (&lt;p&gt;); unescape before parsing.
    unescaped = html.unescape(raw or "")
    text = BeautifulSoup(unescaped, "html.parser").get_text("\n", strip=True)
    text = html.unescape(text)
    text = text.replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_salary(text: str, explicit_salary: str = "") -> str:
    if explicit_salary and explicit_salary.strip():
        return explicit_salary.strip()[:80]
    cleaned = _strip_html(text)
    matches: list[str] = []
    for match in SALARY_RE.finditer(cleaned):
        candidate = re.sub(r"\s+", " ", match.group(0)).strip(" ,.;:")
        # Skip tiny meaningless currency mentions like "$1" or "$2B valuation".
        digits = re.findall(r"\d+", candidate.replace(",", ""))
        if not digits:
            continue
        first_num = int(digits[0])
        if "$" in candidate and first_num < 15 and "k" not in candidate.lower():
            continue
        if candidate not in matches:
            matches.append(candidate)
        if len(matches) >= 2:
            break
    if not matches:
        return "未注明"
    if len(matches) == 2 and all("/hr" in m.lower() or "hour" in m.lower() for m in matches):
        return f"{matches[0]} - {matches[1]}"
    return matches[0][:80]


_BOILERPLATE_RE = re.compile(
    r"^(?:about (?:the |us|company)|who we are|equal opportunity|our benefits|thank you for your interest|"
    r"we are an equal|diversity|accommodation|please note|公司简介|关于我们|福利待遇)",
    re.IGNORECASE,
)


def summarize_jd(text: str, max_sentences: int = 3, max_chars: int = 340) -> str:
    cleaned = _strip_html(text)
    if not cleaned:
        return ""
    lines = [line.strip(" -•·") for line in cleaned.splitlines() if len(line.strip()) >= 16]
    sentences: list[str] = []
    for line in lines:
        if _BOILERPLATE_RE.match(line):
            continue
        parts = re.split(r"(?<=[.!?。！？])\s+", line)
        for part in parts:
            s = part.strip()
            if 18 <= len(s) <= 220 and not _BOILERPLATE_RE.match(s):
                sentences.append(s)
        if len(sentences) >= 12:
            break

    if not sentences:
        return cleaned[:max_chars].strip()

    # Prefer sentences mentioning role actions, requirements, or technical work.
    role_hints = (
        "you'll", "you will", "intern", "graduate", "build", "design", "develop",
        "work on", "responsib", "require", "experience", "python", "c++", "model",
        "负责", "参与", "开发", "要求", "熟悉", "掌握", "算法", "后端", "大模型",
    )
    prioritized = [s for s in sentences if any(h in s.lower() for h in role_hints)]
    chosen: list[str] = []
    for pool in (prioritized, sentences):
        for s in pool:
            if s not in chosen:
                chosen.append(s)
            if len(chosen) >= max_sentences:
                break
        if len(chosen) >= max_sentences:
            break

    joined = " ".join(chosen)
    if len(joined) > max_chars:
        joined = joined[: max_chars - 1].rstrip(" ,;，；") + "…"
    return joined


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

    clean_desc = _strip_html(job.description)
    # Require title to be a tech / AI / quant / data role so company boilerplate ("AI") doesn't pass HR/legal roles.
    if not any(_keyword_present(title_low, kw) for kw in config.title_domain_keywords):
        return None

    # Require graduate/intern signal in title or opening paragraph (e.g. Jane Street "As an intern...").
    level_scope = f"{title_low}\n{clean_desc[:350].lower()}"
    level_hits = [kw for kw in config.level_keywords if _keyword_present(level_scope, kw)]
    if config.require_level_match and not level_hits:
        return None

    combined = f"{job.title}\n{job.location}\n{clean_desc[:2500]}".lower()
    domain_hits = [kw for kw in config.domain_keywords if _keyword_present(combined, kw)]
    if not domain_hits:
        return None

    description = _safe_description(job)
    salary = extract_salary(description, job.salary)
    jd_summary = summarize_jd(description)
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

    title_level_bonus = 15 if any(_keyword_present(title_low, kw) for kw in config.level_keywords) else 0
    domain_bonus = min(20, len(domain_hits) * 3)
    score = region_weight + title_level_bonus + domain_bonus
    tags = list(dict.fromkeys([*level_hits[:2], *domain_hits[:4]]))
    return RankedJob(
        opening=opening,
        key=opening.key,
        region=region,
        score=score,
        salary=salary,
        jd_summary=jd_summary,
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
            company=_display_company(board_token),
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
        salary = ""
        sal_range = item.get("salaryRange")
        if isinstance(sal_range, dict) and sal_range.get("min") and sal_range.get("max"):
            cur = sal_range.get("currency", "USD")
            interval = sal_range.get("interval", "")
            salary = f"{cur} {sal_range['min']:,} - {sal_range['max']:,} {interval}".strip()
        jobs.append(RawJob(
            company=_display_company(slug),
            title=str(item["text"]),
            location=location or "Unspecified",
            source_url=str(item["hostedUrl"]),
            apply_url=str(item.get("applyUrl") or item["hostedUrl"]),
            description="\n".join(part for part in desc_parts if part),
            salary=salary,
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
        salary = ""
        comp = item.get("compensation")
        if isinstance(comp, dict):
            salary = str(comp.get("compensationTierSummary") or "")
        jobs.append(RawJob(
            company=_display_company(board_name),
            title=str(item["title"]),
            location=location or "Unspecified",
            source_url=str(item["jobUrl"]),
            apply_url=str(item.get("applyUrl") or item["jobUrl"]),
            description=str(item.get("descriptionPlain") or item.get("descriptionHtml") or ""),
            salary=salary,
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
            salary=str(item.get("salary") or "").strip(),
            reference=str(item.get("id") or ""),
            source_name="remotive",
            posted_at=str(item.get("publication_date") or ""),
        ))
    return jobs


_TABLE_COL_ALIASES = {
    "company": ("company", "公司", "公司名称", "企业", "企业名称", "employer", "厂", "名称"),
    "title": ("title", "role", "position", "岗位", "职位", "岗位名称", "职位名称", "招聘岗位", "方向"),
    "location": ("location", "city", "base", "base地", "地点", "城市", "工作地点", "工作城市", "地区"),
    "salary": ("salary", "薪资", "待遇", "薪酬", "年薪", "月薪", "日薪", "薪水", "package"),
    "source_url": ("source_url", "url", "link", "apply_url", "链接", "投递链接", "官网链接", "招聘链接", "网申链接", "内推链接"),
    "description": ("description", "jd", "requirements", "岗位描述", "职位描述", "任职要求", "岗位要求", "备注", "详情", "简介"),
    "reference": ("reference", "job_id", "id", "编号", "岗位编号"),
}


def _map_row_fields(row: dict[str, str], idx: int, source_name: str) -> RawJob | None:
    lowered = {k.strip().lower(): v for k, v in row.items() if k}

    def pick(canonical: str) -> str:
        for alias in _TABLE_COL_ALIASES[canonical]:
            val = lowered.get(alias.lower(), "")
            if val and val.strip():
                return val.strip()
        return ""

    company = pick("company")
    title = pick("title")
    location = pick("location") or "深圳"
    salary = pick("salary")
    source_url = pick("source_url")
    description = pick("description")
    reference = pick("reference") or f"{source_name}-{idx}"

    if not company or not title or not source_url.startswith(("http://", "https://")):
        return None
    return RawJob(
        company=company,
        title=title,
        location=location,
        salary=salary,
        source_url=source_url,
        apply_url=source_url,
        description=description,
        reference=reference,
        source_name=source_name,
    )


def parse_feishu_bitable_url(url: str) -> tuple[str, str, str]:
    """Extract (app_token, table_id, view_id) from a Feishu Bitable URL."""
    parsed = urlparse(url.strip())
    match = re.search(r"/base/([A-Za-z0-9]+)", parsed.path)
    if not match:
        raise ValueError("Feishu Bitable URL must contain /base/<app_token>.")
    app_token = match.group(1)
    qs = parse_qs(parsed.query)
    table_id = (qs.get("table") or [""])[0].strip()
    view_id = (qs.get("view") or [""])[0].strip()
    if not table_id:
        raise ValueError("Feishu Bitable URL must include ?table=<table_id>.")
    return app_token, table_id, view_id


def _flatten_feishu_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return str(value).strip()
    if isinstance(value, dict):
        if "link" in value and str(value["link"]).startswith(("http://", "https://")):
            return str(value["link"]).strip()
        if "text" in value:
            return str(value["text"]).strip()
        return " ".join(_flatten_feishu_cell(v) for v in value.values() if _flatten_feishu_cell(v))
    if isinstance(value, list):
        parts = [_flatten_feishu_cell(item) for item in value]
        return ", ".join(p for p in parts if p)
    return str(value).strip()


async def fetch_feishu_bitable(
    client: httpx.AsyncClient,
    bitable_url: str,
    app_id: str,
    app_secret: str,
) -> list[RawJob]:
    """Read job rows from an authorized Feishu Bitable using tenant_access_token."""
    app_token, table_id, view_id = parse_feishu_bitable_url(bitable_url)
    auth_resp = await client.post(
        "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
        json={"app_id": app_id, "app_secret": app_secret},
    )
    auth_resp.raise_for_status()
    auth_payload = auth_resp.json()
    token = auth_payload.get("tenant_access_token")
    if auth_payload.get("code") != 0 or not token:
        raise ValueError(f"Feishu auth failed: {auth_payload.get('msg', 'unknown error')}")

    headers = {"Authorization": f"Bearer {token}"}
    jobs: list[RawJob] = []
    page_token = ""
    idx = 0
    for _ in range(10):  # Up to 5,000 rows safely
        params: dict[str, Any] = {"page_size": 500}
        if view_id:
            params["view_id"] = view_id
        if page_token:
            params["page_token"] = page_token
        resp = await client.get(
            f"https://open.feishu.cn/open-apis/bitable/v1/apps/{app_token}/tables/{table_id}/records",
            headers=headers,
            params=params,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != 0:
            raise ValueError(f"Feishu bitable read failed: {payload.get('msg', 'unknown error')}")
        data = payload.get("data") or {}
        for record in data.get("items") or []:
            idx += 1
            fields = record.get("fields") if isinstance(record, dict) else None
            if not isinstance(fields, dict):
                continue
            flat = {str(k): _flatten_feishu_cell(v) for k, v in fields.items()}
            mapped = _map_row_fields(flat, idx, "feishu_bitable")
            if mapped is not None:
                jobs.append(mapped)
        if not data.get("has_more") or not data.get("page_token"):
            break
        page_token = str(data["page_token"])
    return jobs


def load_csv_jobs(path: Path) -> list[RawJob]:
    """Import jobs exported as CSV from Feishu Bitable / Excel / Notion."""
    if not path.is_file():
        return []
    jobs: list[RawJob] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            return []
        for idx, row in enumerate(reader, 1):
            clean_row = {k: (v or "") for k, v in row.items() if k}
            mapped = _map_row_fields(clean_row, idx, f"csv:{path.name}")
            if mapped is not None:
                jobs.append(mapped)
    return jobs


async def collect_raw_jobs(config: ScoutConfig, base_dir: Path | None = None) -> tuple[list[RawJob], list[str]]:
    raw_jobs: list[RawJob] = []
    warnings: list[str] = []

    for csv_entry in config.sources.csv_files:
        csv_path = Path(csv_entry)
        if not csv_path.is_absolute() and base_dir is not None:
            csv_path = (base_dir / csv_path).resolve()
        raw_jobs.extend(load_csv_jobs(csv_path))

    headers = {
        "User-Agent": "CareerForge-JobScout/1.1 (+https://github.com/KOBE24MAN/careerforge)",
        "Accept": "application/json",
    }
    feishu_url = os.getenv("FEISHU_BITABLE_URL", "").strip() or config.sources.feishu_bitable_url.strip()
    feishu_app_id = os.getenv("FEISHU_APP_ID", "").strip()
    feishu_app_secret = os.getenv("FEISHU_APP_SECRET", "").strip()

    async with httpx.AsyncClient(timeout=20.0, follow_redirects=True, headers=headers) as client:
        tasks: list[tuple[str, Any]] = []
        if feishu_url and feishu_app_id and feishu_app_secret:
            tasks.append(("feishu_bitable", fetch_feishu_bitable(client, feishu_url, feishu_app_id, feishu_app_secret)))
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
            "> 今日未发现符合筛选条件的公开岗位。可以在 `examples/workflow/scout_config.json` 中补充更多目标公司或接入飞书多维表格。",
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
                    f"- [ ] `{item.key}` **{item.opening.company} — {item.opening.title}**\n"
                    f"  - Base：{item.opening.location} ｜ Salary：**{item.salary}** ｜ {badge} ｜ {lang} ｜ 标签：`{tags}` ｜ [查看官网]({item.opening.source_url})\n"
                    f"  - JD 摘要：{item.jd_summary}"
                )
            lines.append("")

        sample_ids = ",".join(item.key for item in (new_jobs or ranked)[:3])
        lines.extend([
            "## 如何批准并生成简历（人工确认后再执行）",
            "",
            "```bash",
            f"cd backend && python -m app.job_scout approve --openings ../.local/scout/openings.json --ids {sample_ids} --run-intake --root ../.local/workflow --date {run_date}",
            "```",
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


def render_daily_html(ranked: list[RankedJob], run_date: str) -> str:
    """Render a standalone interactive HTML daily digest with title, base, salary, and 2-3 sentence JD summary."""
    rows_json = json.dumps(
        [
            {
                "id": item.key,
                "company": item.opening.company,
                "title": item.opening.title,
                "location": item.opening.location,
                "region": item.region,
                "region_label": REGION_LABELS.get(item.region, item.region),
                "salary": item.salary,
                "jd_summary": item.jd_summary,
                "tags": item.matched_tags,
                "lang": "中文" if item.opening.resume_language == "zh" else "EN",
                "url": str(item.opening.source_url),
                "is_new": item.is_new,
            }
            for item in ranked
        ],
        ensure_ascii=False,
    ).replace("</", "<\\/")

    safe_date = html.escape(run_date)
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>CareerForge 每日岗位日报 · {safe_date}</title>
  <style>
    :root {{ --bg:#f8f6f0; --card:#fff; --ink:#15231d; --muted:#5c6a63; --line:#ded9cc; --accent:#0d6b4d; --soft:#e5f3ec; --warn:#b45309; }}
    * {{ box-sizing:border-box; }}
    body {{ margin:0; font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif; background:var(--bg); color:var(--ink); line-height:1.55; }}
    .wrap {{ max-width:980px; margin:0 auto; padding:24px 16px 96px; }}
    header {{ display:flex; flex-wrap:wrap; justify-content:space-between; gap:12px; align-items:flex-end; border-bottom:1px solid var(--line); padding-bottom:16px; margin-bottom:18px; }}
    h1 {{ margin:0; font-size:22px; }}
    .sub {{ color:var(--muted); font-size:13px; margin-top:4px; }}
    .controls {{ display:flex; flex-wrap:wrap; gap:8px; margin-bottom:16px; }}
    .tab {{ border:1px solid var(--line); background:var(--card); color:var(--ink); padding:6px 12px; border-radius:999px; font-size:12px; cursor:pointer; }}
    .tab.active {{ background:var(--accent); color:#fff; border-color:var(--accent); }}
    input[type=search] {{ flex:1; min-width:180px; border:1px solid var(--line); border-radius:999px; padding:6px 14px; font-size:13px; background:var(--card); }}
    .card {{ background:var(--card); border:1px solid var(--line); border-radius:12px; padding:16px; margin-bottom:12px; }}
    .top {{ display:flex; justify-content:space-between; align-items:flex-start; gap:10px; }}
    .title {{ font-weight:700; font-size:15px; }}
    .meta {{ display:flex; flex-wrap:wrap; gap:8px; margin:8px 0; font-size:12px; color:var(--muted); }}
    .pill {{ background:var(--soft); color:var(--accent); padding:2px 8px; border-radius:999px; font-weight:600; }}
    .sal {{ background:#fef3c7; color:var(--warn); padding:2px 8px; border-radius:999px; font-weight:600; }}
    .jd {{ font-size:13px; color:#2b3a33; margin:8px 0 10px; }}
    .foot {{ display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:8px; font-size:12px; color:var(--muted); }}
    a {{ color:var(--accent); text-decoration:none; font-weight:600; }}
    .bar {{ position:fixed; left:0; right:0; bottom:0; background:#10271f; color:#eff8f3; padding:12px 16px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; justify-content:space-between; }}
    .bar code {{ background:#1b3b30; padding:4px 8px; border-radius:6px; font-size:12px; word-break:break-all; }}
    .bar button {{ background:#dbf359; color:#10271f; border:0; border-radius:8px; padding:8px 14px; font-weight:700; cursor:pointer; }}
  </style>
</head>
<body>
  <div class="wrap">
    <header>
      <div>
        <h1>CareerForge 每日岗位日报（{safe_date}）</h1>
        <div class="sub">深圳优先 · 应届/校招/实习 · 0 LLM Token 筛选 · 勾选同意后再生成简历</div>
      </div>
      <div id="stats" class="sub"></div>
    </header>
    <div class="controls">
      <button class="tab active" data-region="all">全部</button>
      <button class="tab" data-region="shenzhen">深圳优先</button>
      <button class="tab" data-region="hong_kong">香港</button>
      <button class="tab" data-region="mainland_china">大陆其他</button>
      <button class="tab" data-region="australia">澳大利亚</button>
      <button class="tab" data-region="remote">远程</button>
      <input id="q" type="search" placeholder="搜索公司、岗位、Base、关键词..." />
    </div>
    <div id="list"></div>
  </div>
  <div class="bar">
    <div>已勾选 <strong id="selCount">0</strong> 个待审批岗位</div>
    <code id="cmd">勾选岗位后自动生成审批命令</code>
    <button id="copyBtn" type="button">复制审批命令</button>
  </div>
  <script>
    const JOBS = {rows_json};
    const RUN_DATE = "{safe_date}";
    let activeRegion = "all";
    const selected = new Set();
    const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({{"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}}[c]));
    function updateBar() {{
      document.getElementById("selCount").textContent = String(selected.size);
      const ids = Array.from(selected).join(",");
      document.getElementById("cmd").textContent = ids
        ? `cd backend && python -m app.job_scout approve --openings ../.local/scout/openings.json --ids ${{ids}} --run-intake --root ../.local/workflow --date ${{RUN_DATE}}`
        : "勾选岗位后自动生成审批命令";
    }}
    function render() {{
      const q = document.getElementById("q").value.trim().toLowerCase();
      const filtered = JOBS.filter((j) => (activeRegion === "all" || j.region === activeRegion) && (!q || `${{j.company}} ${{j.title}} ${{j.location}} ${{j.jd_summary}} ${{j.tags.join(" ")}}`.toLowerCase().includes(q)));
      document.getElementById("stats").textContent = `显示 ${{filtered.length}} / ${{JOBS.length}} 个岗位`;
      document.getElementById("list").innerHTML = filtered.length ? filtered.map((j) => `
        <article class="card">
          <div class="top">
            <label style="display:flex;gap:8px;align-items:flex-start;cursor:pointer">
              <input type="checkbox" data-id="${{esc(j.id)}}" ${{selected.has(j.id) ? "checked" : ""}} />
              <span class="title">${{esc(j.company)}} — ${{esc(j.title)}}</span>
            </label>
            <a href="${{esc(j.url)}}" target="_blank" rel="noreferrer">查看官网 ↗</a>
          </div>
          <div class="meta">
            <span class="pill">📍 Base：${{esc(j.location)}}</span>
            <span class="sal">💰 Salary：${{esc(j.salary)}}</span>
            <span>${{esc(j.region_label)}}</span>
            <span>简历语言：${{esc(j.lang)}}</span>
            <span>ID: <code>${{esc(j.id)}}</code></span>
          </div>
          <p class="jd">${{esc(j.jd_summary)}}</p>
          <div class="foot"><span>标签：${{esc(j.tags.join(" · "))}}</span><span>${{j.is_new ? "🆕 今日新增" : "已见过"}}</span></div>
        </article>`).join("") : `<div class="card">当前筛选条件下暂无岗位。</div>`;
      document.querySelectorAll("input[data-id]").forEach((el) => {{
        el.addEventListener("change", (e) => {{
          const id = e.target.getAttribute("data-id");
          if (e.target.checked) selected.add(id); else selected.delete(id);
          updateBar();
        }});
      }});
    }}
    document.querySelectorAll(".tab").forEach((btn) => btn.addEventListener("click", () => {{
      document.querySelectorAll(".tab").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      activeRegion = btn.getAttribute("data-region");
      render();
    }}));
    document.getElementById("q").addEventListener("input", render);
    document.getElementById("copyBtn").addEventListener("click", () => {{
      const txt = document.getElementById("cmd").textContent;
      if (selected.size && navigator.clipboard) navigator.clipboard.writeText(txt);
    }});
    render();
    updateBar();
  </script>
</body>
</html>
"""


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

    html_text = render_daily_html(ranked, run_date)
    html_path = out_dir / "daily_report.html"
    html_path.write_text(html_text, encoding="utf-8")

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
        "html_path": str(html_path),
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
    run_cmd.add_argument("--out", type=Path, required=True, help="Output directory for openings.json and daily_report.{md,html}")
    run_cmd.add_argument("--seen", type=Path, default=None, help="Optional path to seen.json state file")
    run_cmd.add_argument("--csv", type=Path, default=None, help="Optional CSV exported from Feishu Bitable / Excel")
    run_cmd.add_argument(
        "--date",
        default=datetime.now(UTC).date().isoformat(),
        help="Run date YYYY-MM-DD",
    )

    approve_cmd = sub.add_parser("approve", help="Approve specific job IDs for resume generation")
    approve_cmd.add_argument("--openings", type=Path, required=True, help="Path to scouted openings.json")
    approve_cmd.add_argument("--ids", required=True, help="Comma-separated 12-char job IDs from daily_report")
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
