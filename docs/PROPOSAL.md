# CareerForge Project Proposal

## 1. Problem

Job seekers move between job pages, generic chatbots, and Overleaf. Generic language models may improve apparent JD alignment by inventing technologies, metrics, or responsibilities. Resume source and interview preparation then drift away from the same evidence.

CareerForge combines them in one evidence-grounded application workspace. The user maintains one verified Fact Ledger; each application selects, orders, and clarifies those facts for a target role.

## 2. Target users

- Graduate software, AI application, Agent, RAG, and product engineers
- Candidates applying across Australia, Greater Bay Area, and Hong Kong
- Developers who want one portfolio project demonstrating APIs, Agent orchestration, security, frontend, backend, and documentation

## 3. MVP user flow

1. Enter identity, education, and one verified fact per line.
2. Choose Offline, DeepSeek, OpenAI, OpenRouter, or a custom provider.
3. Paste a JD or provide a public URL.
4. Parse requirements and build requirement-to-fact mappings.
5. Generate grounded patches; reject unknown fact IDs and new numeric claims.
6. Produce structured resume data, LaTeX, Overleaf ZIP, optional PDF, and interview questions.
7. Edit LaTeX, recompile, review manually, and download.

## 4. Functional requirements

- FR-1: Provider tests never persist credentials.
- FR-2: JD parsing supports pasted text and public HTML pages.
- FR-3: Every rewrite includes at least one existing fact ID.
- FR-4: Unsupported requirements remain visible gaps.
- FR-5: Output includes resume JSON, LaTeX, ZIP, and interview kit.
- FR-6: The UI exposes an Agent trace and editable LaTeX.
- FR-7: The core workflow runs without a paid API.

## 5. Non-functional requirements

- Security: SSRF guard, LaTeX denylist, no shell escape, timeouts, and no key persistence.
- Reliability: provider failure falls back to deterministic grounding.
- Explainability: fact IDs, requirement IDs, coverage labels, and trace nodes.
- Portability: Windows scripts and Docker Compose.
- Testability: fixed offline inputs and no network dependency in the core test suite.

## 6. Success metrics

- 100% of output patches reference known verified fact IDs.
- 100% rejection of newly introduced numbers in the fixed hallucination test.
- Offline end-to-end generation completes on CPU.
- Frontend production build and backend tests pass.
- Portfolio demo from input to downloadable ZIP completes within three minutes.

## 7. Roadmap

### V1 - delivered here

Full local workflow, multi-provider gateway, offline fallback, SQLite audit records, LaTeX/ZIP artifacts, optional PDF compile, interview kit, and tests.

### V1.1

- Fact editor with categories, dates, and source attachments
- bilingual English/Chinese resume mode
- cited company research
- richer ATS scoring and regression evaluation data

### V2

- user-authorized browser extension for JD capture
- human approval checkpoints in LangGraph
- encrypted multi-user storage and authentication
- network-disabled container-per-job compilation queue
