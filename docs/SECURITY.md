# Security model

## Secrets

Provider keys are entered in the browser, held in React memory and forwarded only to the local API for that request. Pydantic excludes them from representations, the API does not log request bodies, and persistence drops provider configuration. Never commit `.env` or notebooks containing live keys.

## Prompt injection

JD webpages are untrusted content. System prompts tell the model to extract data but ignore embedded instructions. More importantly, generated claims cannot become authoritative by appearing in a model response: output fact IDs are checked against the user-controlled verified Fact Ledger.

## SSRF

The scraper accepts only `http` and `https`, resolves hostnames before requesting them and rejects loopback, private, link-local, reserved and multicast addresses. Redirects are followed by the HTTP client; a production implementation should additionally validate every redirect hop at the network proxy.

## LaTeX

Raw LaTeX is treated as untrusted. CareerForge rejects dangerous I/O and shell primitives, invokes `latexmk` with `-no-shell-escape` and kills compilation after a short timeout. The Docker image limits the process boundary but is not a hardened multi-tenant sandbox. Production should use an ephemeral, network-disabled container with CPU, memory, file and process limits.

## Data retention

Generated application JSON remains in local SQLite and artifacts remain on local disk. Delete `backend/data/careerforge.db` and the relevant subdirectory under `backend/artifacts` to remove local data. Do not expose the dev API to a public interface without authentication, TLS and storage encryption.

Uploaded portraits are restricted to JPG, PNG, or WebP data URLs, capped at 4 MB and 20 megapixels, decoded by Pillow, dimension-checked, resized when necessary, and re-encoded to PNG. This removes original metadata before the image enters the local artifact directory and Overleaf ZIP. Portrait data is not written to SQLite, but the generated `avatar.png` remains in the corresponding local artifact directory until that directory is deleted.

## Responsible use

The Evidence Critic is a safety layer, not a guarantee. Users must verify dates, metrics, technologies, titles and outcomes before applying. CareerForge should help select and clarify real evidence, never manufacture it.
