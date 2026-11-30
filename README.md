# CareerForge | Evidence-grounded Resume & Interview Agent

CareerForge is a portfolio-ready full-stack AI Agent. It accepts a candidate profile, education, verified experience facts, and a target job description, then produces grounded resume rewrites, ATS-friendly LaTeX, an Overleaf ZIP, optional PDF preview, and role-specific interview questions.

The key design is **Fact Ledger -> JD Parser -> Evidence Matcher -> Grounded Rewriter -> Evidence Critic -> LaTeX Compiler**. Every rewrite must cite one or more known `fact_id` values. Unsupported requirements remain visible as honest gaps.

中文：输入已核验经历和岗位 JD，生成中英文简历、证据映射、面试题及 Overleaf ZIP。支持离线运行和批量岗位台账；示例资料全部用于演示，请替换后再用于真实求职。

## Portfolio highlights

- DeepSeek, OpenAI, OpenRouter, and custom OpenAI-compatible gateways
- Deterministic offline mode that needs no paid API
- Generic JD retrieval through JobPosting metadata, embedded JSON, safe HTML extraction, and optional site adapters
- Chinese/English resume switch with an optional Chinese-resume avatar upload
- Traceable requirement-to-fact mapping and numeric-claim validation
- Structured resume, editable LaTeX, Overleaf ZIP, and PDF preview
- Technical, behavioral, and gap-handling interview questions
- FastAPI + SQLite + React/vinext full-stack architecture
- API keys are never written to files, SQLite, or logs
- Pytest backend suite and Node server-render smoke test
- Batch intake with input validation, automatic regeneration after evidence/JD/template changes, and safe reuse
- Short SQLite transactions, recoverable generation leases, and preserved application outcomes
- GitHub Actions checks for backend, frontend lint/types, build, and server rendering

## Architecture

```mermaid
flowchart LR
    A[Candidate profile and verified facts] --> L[Fact Ledger]
    J[JD URL or pasted text] --> P[Generic JD Parser]
    L --> M[Evidence Matcher]
    P --> M
    M --> R[Grounded Rewriter]
    R --> C[Evidence Critic]
    C --> D[Structured Resume]
    C --> Q[Interview Kit]
    D --> T[Jinja2 LaTeX]
    T --> X[latexmk / XeLaTeX]
    X --> V[PDF preview and Overleaf ZIP]
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design and [docs/PROMPT_PACK.md](docs/PROMPT_PACK.md) for the complete prompt contracts.

## Quick start on Windows

Requirements: Node.js 22.13+, Python 3.11+. Local PDF compilation also needs `latexmk` plus XeLaTeX (or Tectonic). Without TeX, the application still generates `.tex` and an Overleaf ZIP.

```powershell
git clone https://github.com/KOBE24MAN/careerforge.git
cd careerforge
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Terminal 1:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-backend.ps1
```

Terminal 2:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-frontend.ps1
```

Open <http://127.0.0.1:3000>. API documentation is at <http://127.0.0.1:8000/docs>.

### Batch workflow in one command

After setup, generate the fictional sample application packs:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\run-workflow.ps1
```

This initializes an ignored `.local/workflow/` directory, validates every selected portfolio, and creates `queue.md`, versioned resume packages and `evidence.json`. Without a TeX compiler the queue explicitly shows `needs_pdf` and the editable Overleaf ZIP remains usable. Repeated runs reuse verified PDFs; changes to the profile, JD, language, templates or engine trigger a new version. Failed refreshes retain the previous PDF. Submitted and skipped applications keep their original snapshots.

See [the batch workflow guide](docs/JOB_WORKFLOW.md) for portable CLI commands, finance portfolios, refresh, retry and outcome tracking. Keep personal profiles and generated files in an ignored directory or outside the repository.

The development frontend calls `/careerforge-api/*` on port 3000; Vite proxies
those requests to the loopback FastAPI service, avoiding browser CORS and
private-network restrictions. Override `CAREERFORGE_API_PROXY_TARGET` only when
the backend runs at a different internal address.

### Docker with a complete TeX environment

```powershell
docker compose up --build
```

The backend image includes XeLaTeX and `latexmk`, so the PDF preview path works out of the box. The first image build is relatively large.

## Provider setup

Choose a provider in the UI and paste the key into the password field.

| Provider | Base URL | Example model |
|---|---|---|
| DeepSeek | `https://api.deepseek.com` | `deepseek-v4-flash` |
| OpenAI | `https://api.openai.com/v1` | a current chat model available to the account |
| OpenRouter | `https://openrouter.ai/api/v1` | a provider/model slug |
| Custom | an OpenAI-compatible base URL | provider-specific |
| Offline | none | `offline` |

The key stays in React memory and is sent only with the current request to the local FastAPI service. Do not store a live key in a notebook, Git repository, or screenshot. Rotate any key that has previously been shared in plaintext.

The UI starts in Offline mode. When choosing a hosted provider, enter a model available to your account; custom gateways also need a base URL. Candidate drafts are saved in this browser's local storage, while API keys and portraits are excluded from that storage.

## Project structure

```text
app/                     React/vinext frontend
backend/app/             API, Agent workflow, LLM gateway, SQLite, LaTeX
backend/templates/       ATS-safe Jinja2 LaTeX template
backend/tests/           grounding, security, and API tests
docs/                    proposal, architecture, prompt, and security docs
examples/                safe demo candidate facts and JD
examples/workflow/       fictional batch profile, finance facts, and bilingual openings
notebooks/               Colab/offline evaluation notebook
scripts/                 Windows setup, run, and check scripts
.github/workflows/       automated verification on pushes and pull requests
.openai/hosting.json      Sites-compatible frontend metadata
```

## Verification

Windows:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\check.ps1
```

Linux / macOS:

```bash
make setup
make check
```

To run backend tests directly, run them from `backend/` after installing `backend/requirements-dev.txt` (`cd backend && python -m pytest && ruff check app tests`).

The check script runs frontend lint, TypeScript, one production build with a rendered-HTML smoke test, backend Ruff lint, and backend regression tests. Backend tests use temporary databases/artifacts and mock compilation, so they need neither API keys nor TeX downloads. Actual PDF generation requires the compiler environment described above.

A strong interview demo is:

1. Start in Offline mode and show reproducible requirement-to-fact mappings.
2. Add DeepSeek and explain that the model proposes wording while deterministic code remains the authority.
3. Add a requirement absent from the Fact Ledger and show an honest gap instead of a hallucination.
4. Download the Overleaf ZIP and explain the local `-no-shell-escape` and unsafe-primitive checks.

For Chinese campus applications, switch to 中文简历 and optionally upload a JPG, PNG, or WebP portrait. CareerForge validates and re-encodes the image as `avatar.png`, includes it in the Overleaf package, and keeps English CVs photo-free. The parser is not tied to one employer: it first looks for standard `JobPosting` data and common embedded JSON, then uses a small adapter registry for dynamic sites, and finally falls back to readable page text.

## Limitations

- Some job sites require login, use CAPTCHA, prohibit automated retrieval, or hide data behind unsupported JavaScript APIs. Paste the JD in those cases; adding a site adapter does not change resume generation.
- String rules cannot prove full semantic support. V1 guarantees known fact IDs and no new numeric claims, and requires human review before submission.
- Raw LaTeX should run in an isolated container in production. Local mode adds a timeout, `-no-shell-escape`, and a denylist, but is not a multi-tenant sandbox.
- CareerForge does not replace professional career, immigration, or legal advice.

## License

The repository is an independent implementation released under the MIT License. Third-party dependencies retain their respective licenses.
