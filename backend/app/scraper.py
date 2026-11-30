from __future__ import annotations

import ipaddress
import json
import re
import socket
from collections import Counter
from urllib.parse import parse_qs, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

TECH_TERMS = [
    "python", "typescript", "javascript", "react", "next.js", "fastapi", "django",
    "sql", "postgresql", "sqlite", "mysql", "redis", "kafka", "mongodb",
    "docker", "kubernetes", "aws", "azure", "gcp", "terraform", "cloud",
    "langchain", "langgraph", "rag", "retrieval", "agent", "llm", "prompt",
    "pytorch", "transformers", "qlora", "vllm", "cuda", "bm25",
    "machine learning", "deep learning", "nlp",
    "iot", "mqtt", "embedded", "linux", "c++", "c#", "go", "java", "rust",
    "git", "ci/cd", "rest api", "grpc", "graphql",
    "microservices", "observability", "evaluation", "testing", "agile", "scrum",
    "分布式系统", "消息总线", "日志分析", "自动化测试", "单元测试", "代码审查",
    "性能监测", "可观测性", "网络通信", "协议交互", "灰度发布", "自动驾驶",
    "无人车", "车云通信", "软件工程", "人工智能", "后端开发", "性能优化",
    "大模型", "模型评测", "数据处理", "接口开发", "服务稳定性", "问题定位",
    "高并发", "微服务", "机器学习", "深度学习",
]

MEITUAN_JOB_HOSTS = {"hr.meituan.com", "zhaopin.meituan.com", "jobs.meituan.com"}
MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 5 * 1024 * 1024

TITLE_KEYS = ("title", "name", "jobTitle", "jobName", "positionName", "positionTitle")
DESCRIPTION_KEYS = ("description", "desc", "jobDescription", "positionDescription")
RESPONSIBILITY_KEYS = ("responsibilities", "jobDuty", "duties", "jobResponsibilities")
REQUIREMENT_KEYS = ("qualifications", "requirements", "jobRequirement", "basicQualifications")
PREFERRED_KEYS = ("preferredQualifications", "precedence", "preferred", "niceToHave")
COMPANY_KEYS = ("companyName", "company", "organizationName", "brandName")

KEYWORD_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9+#]*(?:[./-][a-zA-Z0-9+#]+)*")
KEYWORD_STOPWORDS = {
    "and", "the", "with", "for", "you", "your", "our", "are", "this", "that",
    "will", "from", "have", "has", "into", "team", "teams", "role", "work",
    "working", "using", "experience", "skills", "including", "about", "their",
    "they", "who", "built", "build", "created", "create", "implemented",
    "implement", "developed", "develop", "designed", "design", "packaged",
    "documented", "maintain", "deliver", "collaborate", "communicate", "clearly",
    "write", "steps", "local", "service", "services", "system", "systems",
    "application", "applications", "project", "projects", "product", "products",
    "software", "engineering", "engineer", "technical", "production", "pipeline",
    "pipelines", "workflow", "workflows", "suite", "tools", "tool", "required",
    "preferred", "must", "strong", "ability", "knowledge", "candidate",
    "candidates", "opportunity", "opportunities", "company", "position",
    "graduate", "years", "degree", "bachelor", "master", "related", "based",
}

_TECH_TERM_PATTERNS: list[tuple[str, re.Pattern[str] | None]] = []
for _term in TECH_TERMS:
    if re.search(r"[\u4e00-\u9fff]", _term):
        _TECH_TERM_PATTERNS.append((_term, None))
    else:
        right = r"(?![a-z0-9+#])" if _term[-1] in "+#" else r"(?![a-z0-9])"
        _TECH_TERM_PATTERNS.append((_term, re.compile(rf"(?<![a-z0-9]){re.escape(_term)}{right}")))


def _validate_public_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ValueError("Only public http/https job URLs are supported.")
    if parsed.hostname.lower() in {"localhost", "localhost.localdomain"}:
        raise ValueError("Local addresses are not allowed.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or 443, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise ValueError("The job URL hostname could not be resolved.") from exc
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0])
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or ip.is_unspecified
        ):
            raise ValueError("Private or reserved network addresses are not allowed.")


async def _fetch_meituan_job(client: httpx.AsyncClient, url: str) -> dict[str, str]:
    parsed = urlparse(url)
    job_ids = parse_qs(parsed.query).get("jobUnionId", [])
    if not job_ids or not job_ids[0].isdigit():
        raise ValueError("The Meituan job URL is missing a valid jobUnionId.")

    endpoint = f"https://{parsed.hostname}/api/official/job/getJobDetail"
    headers = {
        "Origin": f"https://{parsed.hostname}",
        "Referer": url,
        "Content-Type": "application/json",
    }
    response = await client.post(
        endpoint,
        headers=headers,
        json={"jobUnionId": job_ids[0], "jobShareType": "1"},
    )
    response.raise_for_status()
    try:
        payload = response.json()
    except ValueError as exc:
        raise ValueError("Meituan returned a non-JSON job-detail response.") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    if payload.get("status") != 1 or not isinstance(data, dict):
        raise ValueError(str(payload.get("message") or "Meituan did not return job details."))

    sections = [
        ("部门介绍", data.get("departmentIntro")),
        ("岗位职责", data.get("jobDuty")),
        ("任职要求", data.get("jobRequirement")),
        ("优先条件", data.get("precedence")),
        ("岗位亮点", data.get("highLight")),
    ]
    text_parts = [f"职位名称：{data.get('name', '')}"]
    cities = "、".join(item.get("name", "") for item in data.get("cityList", []) if isinstance(item, dict))
    if cities:
        text_parts.append(f"工作城市：{cities}")
    for heading, content in sections:
        if content:
            text_parts.extend([heading, str(content).strip()])
    description = "\n\n".join(text_parts).strip()
    if len(description) < 80:
        raise ValueError("Meituan returned a job record without enough description text.")
    return {
        "description": description[:60_000],
        "company": "美团",
        "title": str(data.get("name") or "").strip(),
        "source": "meituan_public_api",
    }


def _clean_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "\n".join(_clean_text(item) for item in value if _clean_text(item))
    if isinstance(value, dict):
        return "\n".join(_clean_text(item) for item in value.values() if _clean_text(item))
    text = BeautifulSoup(str(value), "html.parser").get_text("\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _first_text(data: dict, keys: tuple[str, ...]) -> str:
    for key in keys:
        value = _clean_text(data.get(key))
        if value:
            return value
    return ""


def _job_candidate(data: dict) -> tuple[int, dict[str, str]] | None:
    raw_type = data.get("@type", "")
    types = raw_type if isinstance(raw_type, list) else [raw_type]
    is_job_posting = any(str(item).lower() == "jobposting" for item in types)
    title = _first_text(data, TITLE_KEYS)
    description = _first_text(data, DESCRIPTION_KEYS)
    responsibilities = _first_text(data, RESPONSIBILITY_KEYS)
    requirements = _first_text(data, REQUIREMENT_KEYS)
    preferred = _first_text(data, PREFERRED_KEYS)

    sections = []
    for heading, content in (
        ("岗位描述", description),
        ("岗位职责", responsibilities),
        ("任职要求", requirements),
        ("优先条件", preferred),
    ):
        if content:
            sections.extend([heading, content])
    combined = "\n\n".join(sections).strip()
    if len(combined) < 80:
        return None

    organization = data.get("hiringOrganization")
    company = ""
    if isinstance(organization, dict):
        company = _clean_text(organization.get("name"))
    if not company:
        company = _first_text(data, COMPANY_KEYS)
    score = (10 if is_job_posting else 0) + sum(bool(value) for value in (title, description, responsibilities, requirements, preferred))
    return score, {
        "description": combined[:60_000],
        "company": company[:160],
        "title": title[:160],
        "source": "json_ld" if is_job_posting else "embedded_json",
    }


def _walk_json(value: object, depth: int = 0):
    if depth > 8:
        return
    if isinstance(value, dict):
        yield value
        for item in list(value.values())[:120]:
            yield from _walk_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value[:120]:
            yield from _walk_json(item, depth + 1)


def _extract_embedded_job(soup: BeautifulSoup) -> dict[str, str] | None:
    candidates: list[tuple[int, dict[str, str]]] = []
    scripts = soup.find_all("script", attrs={"type": re.compile(r"(?:ld\+json|application/json)", re.IGNORECASE)})
    next_data = soup.find("script", id="__NEXT_DATA__")
    if next_data and next_data not in scripts:
        scripts.append(next_data)
    for script in scripts[:40]:
        raw = script.string or script.get_text("", strip=True)
        if not raw or len(raw) > 2_000_000:
            continue
        try:
            payload = json.loads(raw)
        except (TypeError, json.JSONDecodeError):
            continue
        for item in _walk_json(payload):
            candidate = _job_candidate(item)
            if candidate:
                candidates.append(candidate)
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _site_adapter(parsed_url):
    if parsed_url.hostname in MEITUAN_JOB_HOSTS and parsed_url.path.endswith("/position/detail"):
        return _fetch_meituan_job
    return None


async def fetch_job_page(url: str) -> dict[str, str]:
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; CareerForge/1.1; +local portfolio app)",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.7",
    }
    current_url = url
    response: httpx.Response | None = None
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=False, headers=headers) as client:
        for _ in range(MAX_REDIRECTS + 1):
            _validate_public_url(current_url)
            parsed = urlparse(current_url)
            adapter = _site_adapter(parsed)
            if adapter:
                return await adapter(client, current_url)
            response = await client.get(current_url)
            if 300 <= response.status_code < 400 and response.headers.get("location"):
                current_url = urljoin(current_url, response.headers["location"])
                continue
            break
        else:
            raise ValueError("Too many redirects while fetching the job URL.")

    assert response is not None
    if 300 <= response.status_code < 400:
        raise ValueError("Too many redirects while fetching the job URL.")
    response.raise_for_status()
    if "text/html" not in response.headers.get("content-type", ""):
        raise ValueError("The URL did not return an HTML page.")
    if len(response.content) > MAX_PAGE_BYTES:
        raise ValueError("The job page exceeded the 5 MB safety limit.")
    soup = BeautifulSoup(response.text, "html.parser")
    embedded_job = _extract_embedded_job(soup)
    if embedded_job:
        return embedded_job
    for tag in soup(["script", "style", "nav", "footer", "noscript", "svg", "form"]):
        tag.decompose()
    container = soup.find("main") or soup.find("article") or soup.body or soup
    text = container.get_text("\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) < 80:
        raise ValueError(
            "This job site loads its description dynamically and exposes no supported structured job data. "
            "Paste the job description manually; a site adapter can be added without changing the resume workflow."
        )
    return {"description": text[:60_000], "company": "", "title": "", "source": "html"}


def extract_tech_terms(text: str) -> list[str]:
    lowered = text.lower()
    found: list[str] = []
    for term, pattern in _TECH_TERM_PATTERNS:
        if (pattern is None and term in lowered) or (pattern is not None and pattern.search(lowered)):
            found.append(term)
    return found


def extract_keywords(text: str, limit: int = 18) -> list[str]:
    found = extract_tech_terms(text)
    tokens = KEYWORD_TOKEN_RE.findall(text.lower())
    common = [
        word
        for word, _ in Counter(t for t in tokens if len(t) >= 3 and t not in KEYWORD_STOPWORDS).most_common(30)
    ]
    unique: list[str] = []
    for item in found + common:
        if item not in unique:
            unique.append(item)
    return unique[:limit]


_REQ_HEADING_RE = re.compile(
    r"^(?:任职要求|岗位要求|职位要求|基本要求|资格要求|requirements?|qualifications?|what you(?:'ll)? bring)[:：]?$",
    re.IGNORECASE,
)
_PREF_HEADING_RE = re.compile(
    r"^(?:优先条件|加分项|preferred(?: qualifications)?|nice to have|bonus)[:：]?$",
    re.IGNORECASE,
)
_RESP_HEADING_RE = re.compile(
    r"^(?:岗位职责|工作职责|职位描述|岗位描述|responsibilities|what you(?:'ll)? do)[:：]?$",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(r"^(?:[\-*•·]\s*|\d+[、.．)）]\s*)")


def _clean_sentence(raw: str) -> str:
    return _BULLET_PREFIX_RE.sub("", raw.strip()).strip()


def deterministic_parse(text: str) -> dict:
    cleaned = re.sub(r"[ \t]+", " ", text).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)

    requirement_markers = (
        "require", "must", "you have", "experience", "proficien", "knowledge",
        "familiar", "degree", "ability", "skill", "要求", "学历", "熟悉", "掌握",
        "具备", "优先", "专业", "实习", "能力", "基础", "了解", "本科", "硕士", "学位",
    )
    responsibility_markers = (
        "build", "design", "develop", "deliver", "collaborate", "maintain", "lead", "implement",
        "负责", "开发", "参与", "协助", "建设", "维护", "排查", "优化", "测试", "交付",
    )

    section = "general"
    candidates: list[tuple[str, str]] = []
    for line in cleaned.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if _REQ_HEADING_RE.match(stripped):
            section = "requirements"
            continue
        if _PREF_HEADING_RE.match(stripped):
            section = "preferred"
            continue
        if _RESP_HEADING_RE.match(stripped):
            section = "responsibilities"
            continue
        parts = re.split(r"(?<=[.!?。！？；;])\s+|(?<![\d.])(?=\d+[、.．]\s*(?!\d))", stripped)
        for part in parts:
            sentence = _clean_sentence(part)
            if 10 <= len(sentence) <= 360:
                candidates.append((sentence, section))

    reqs: list[tuple[str, str]] = []
    responsibilities: list[str] = []
    for sentence, sec in candidates:
        low = sentence.lower()
        is_req = sec in {"requirements", "preferred"} or any(m in low for m in requirement_markers)
        is_resp = sec == "responsibilities" or any(m in low for m in responsibility_markers)
        if is_req and all(existing != sentence for existing, _ in reqs):
            reqs.append((sentence, sec))
        if is_resp and sentence not in responsibilities:
            responsibilities.append(sentence)

    # Concise JDs often describe core technical expectations inside responsibility sentences.
    if len(reqs) < 3:
        seen = {sentence for sentence, _ in reqs}
        for sentence in responsibilities:
            if sentence not in seen:
                reqs.append((sentence, "context"))
                seen.add(sentence)
            if len(reqs) >= 6:
                break

    if not reqs:
        reqs = [(sentence, sec) for sentence, sec in candidates[:8]]

    requirements = []
    for idx, (sentence, sec) in enumerate(reqs[:10], 1):
        low = sentence.lower()
        if sec == "preferred" or any(x in low for x in ("prefer", "优先", "加分", "nice to have")):
            priority = "preferred"
        elif sec == "requirements" or any(x in low for x in ("must", "required", "minimum", "要求", "需", "不少于")):
            priority = "must"
        else:
            priority = "context"
        requirements.append({
            "requirement_id": f"R{idx}",
            "text": sentence,
            "priority": priority,
            "keywords": extract_keywords(sentence, 6),
        })
    return {
        "summary": candidates[0][0] if candidates else cleaned[:240],
        "requirements": requirements,
        "responsibilities": responsibilities[:8],
        "keywords": extract_keywords(cleaned),
    }
