# Initial Project Audit

Audit date: 2026-12-29

## Summary

ResearchAI is a full-stack React/FastAPI application with authentication, scholarly discovery,
PDF processing, RAG search, Llama/OpenAI-compatible chat, reports, subscriptions, and Docker
deployment configuration. The existing backend suite passed 20 tests before code changes, and
the existing frontend suite passed 4 smoke tests. The first audit found no startup failure in
the backend test environment, but it identified production-hardening and optimization work.

## Initial Findings

| Area | Finding | Priority |
|---|---|---|
| Backend | The stale `backend/.venv` interpreter points to a removed Python 3.14 installation and cannot run pytest. | High |
| Backend | `backend/.venv-local` is usable with Python 3.13 and is the required validation environment. | Verified |
| Backend | Health endpoint is available and returned `ok`/`ResearchAI API`. | Verified |
| Backend | Tests cover authentication, RAG, reports, Stripe, queue, uploads, security, and health. | Verified |
| Frontend | 11 React `set-state-in-effect` lint warnings are present across lifecycle-heavy views. | Medium |
| Frontend | Vite build succeeds, but the initial JavaScript bundle is 533.52 kB and is over the 500 kB warning threshold. | Medium |
| Frontend | No route-based React lazy loading is implemented; workspace pages are statically imported. | Medium |
| Frontend | Frontend development server was not running during the initial check. | Operational |
| API | Frontend API calls use relative `/api/v1` URLs, which is suitable for same-origin deployment but can require proxy configuration in development. | Verified |
| API | The API client rotates expired access tokens and clears invalid refresh credentials. | Verified |
| AI/ML | AI chat and structured analysis use an external OpenAI-compatible Llama endpoint. | Verified |
| AI/ML | RAG uses configured Llama embeddings with a deterministic lexical fallback. | Verified |
| AI/ML | No local training script, evaluation script, dataset, saved trained model, or model-loading pipeline was found in the initial source audit. | High |
| AI/ML | This project does not currently provide a real trainable ML/DL classifier. No fabricated training metrics should be reported. | Verified |
| Database | SQLite is the local fallback and PostgreSQL is supported for production. | Verified |
| Database | SQLAlchemy initialization creates missing tables and Alembic migrations also exist. | Verified |
| Security | Secret audit passed for `.env`, `.env.example`, and `.env.production.example`. | Verified |
| Security | Production validation rejects weak JWT secrets, wildcard CORS, invalid HTTPS CORS, and unsupported SQLite. | Verified |
| Docker | Docker Compose defines PostgreSQL, Redis, MinIO, backend, worker, frontend, and optional Ollama services. | Verified |
| Docker | Docker CLI was unavailable during the initial audit, so container verification remains blocked. | High |
| Deployment | Production compose depends on the Caddy deployment file; exact production configuration must be environment-verified separately. | Medium |

## Architecture Verified

- Frontend: React 19, Vite, Chart.js, Lucide.
- Backend: FastAPI, SQLAlchemy, Alembic, JWT refresh rotation, Argon2.
- AI: OpenAI-compatible Llama API plus ChromaDB RAG.
- Documents: PyMuPDF, OCR fallback, PDF/DOCX/CSV/Excel exports.
- Storage: local filesystem or S3/MinIO.
- Infrastructure: Docker Compose, PostgreSQL, Redis, MinIO, Caddy.

## Scope of Subsequent Changes

The changes will prioritize verified defects and preserve existing endpoints and UI behavior.
No local ML training pipeline will be fabricated because no legitimate training dataset or
model artifact is currently available. External Llama capability will be verified through
configuration-aware behavior and live endpoint tests only.
