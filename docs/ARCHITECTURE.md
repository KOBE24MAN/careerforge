# Architecture

## Components

### Frontend

`app/CareerForgeApp.tsx` is a client-side application workspace. It keeps the provider key and optional portrait in memory, collects candidate facts and calls the local FastAPI service. It renders a browser-native PDF iframe when a compiled artifact exists and otherwise renders a structured HTML resume preview. The portrait is only used by the Chinese resume mode.

### API

`backend/app/main.py` exposes four workflow endpoints:

- `POST /api/provider/test`
- `POST /api/jd/parse`
- `POST /api/generate`
- `POST /api/compile`

Artifacts are downloaded from a narrow allowlisted route. FastAPI also publishes an OpenAPI explorer at `/docs`.

### Agent workflow

```text
Load verified facts
  -> parse untrusted JD
  -> map each requirement to fact IDs
  -> optionally ask an LLM for JSON rewrites
  -> validate IDs and numeric claims
  -> build resume + interview kit
  -> render LaTeX
  -> compile or create Overleaf package
```

### Generic JD retrieval

Public job URLs pass through SSRF validation and then a layered extractor:

1. A small hostname/path adapter registry handles known dynamic career sites when they expose a stable public detail endpoint.
2. Standards-first extraction reads Schema.org `JobPosting` JSON-LD.
3. A bounded walker checks common `application/json` and `__NEXT_DATA__` payloads for job-shaped objects.
4. Server-rendered pages fall back to readable `main`/`article` text.
5. Login-, CAPTCHA-, or policy-blocked pages fall back to user-pasted JD text.

Adapters only produce normalized company, title, description, and source fields. There are no company-specific resume templates.

This is intentionally implemented as explicit Python stages instead of a framework-heavy graph. Each node is independently testable and the response contains a trace. A later version can move the same typed state into LangGraph without changing endpoint contracts.

### Persistence

SQLite stores application metadata and generated results. It does not store provider credentials. Large generated files remain in `backend/artifacts/<artifact_id>`; SQLite stores only artifact metadata and relative URLs. Indexes cover the expected `company/status` and `application_id` access patterns.

### Batch application workflow

`backend/app/job_workflow.py` is an offline CLI built on the same matcher and templates. It validates profile references and all selected portfolios before generation. Its separate private SQLite queue records stable opening IDs, input fingerprints, versioned artifact paths and generation leases. A short transaction claims a task; generation and TeX compilation run outside the write transaction; a token-checked update finalizes it. Concurrent runs reuse an active lease, and human-recorded application outcomes take priority. Failed refreshes retain the previous usable PDF and remain eligible for retry. See [JOB_WORKFLOW.md](JOB_WORKFLOW.md).

### LLM boundary

All supported hosted providers use an OpenAI-compatible chat-completions transport. The model only proposes structured JSON. Deterministic code owns:

- URL safety checks
- Fact Ledger authority
- requirement/fact IDs
- numeric-claim validation
- final LaTeX escaping and compilation
- persistence with credential fields removed

### Failure behavior

- No API key: deterministic offline engine.
- Provider/network error: parser or rewriter falls back, with a warning and trace state.
- Blocked/dynamic job site: user pastes JD.
- Invalid portrait: request is rejected before LaTeX compilation; valid images are re-encoded as a metadata-free PNG.
- No local TeX: `.tex` and Overleaf ZIP still download; Docker provides the complete compiler.
- Unsafe LaTeX: request rejected before process execution.
