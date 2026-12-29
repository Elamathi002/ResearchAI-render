# ResearchAI – Intelligent AI-Powered Academic Research Platform

## 1. Project Introduction

ResearchAI is a full-stack academic research platform for discovering scholarly publications, processing research PDFs, running grounded RAG Q&A, comparing studies, computing semantic similarity, detecting research gaps, and exporting structured academic reports.

## 2. Project Architecture

```text
React 19 + Vite (lazy-loaded SPA)
        │
        ▼  /api/v1/*
FastAPI Backend (JWT + Argon2, TrustedHost, CSP/HSTS, X-Request-ID)
   ├── PostgreSQL (prod, pooled SQLAlchemy + Alembic) / SQLite (local dev)
   ├── Redis (optional cache, distributed rate limiting, job signaling)
   ├── S3 / MinIO (persistent PDF & report object storage) / local storage
   ├── ChromaDB (per-user vector collections for RAG)
   ├── Background Worker (atomic DB queue + Redis wake-up, PyMuPDF + OCR)
   └── Modular LLM Provider (Llama/Ollama/vLLM, OpenAI, Groq, Together, OpenAI-compatible)
```

## 3. Technology Stack

- **Frontend:** React 19, Vite 8 (`React.lazy` + `Suspense` route code splitting), Chart.js, Lucide React, Web Speech API, oxlint
- **Backend:** Python 3.12+/3.13, FastAPI, SQLAlchemy, Alembic, Pydantic Settings, Argon2, PyJWT, httpx
- **AI & Search:** Modular OpenAI-compatible LLM provider (`llama`, `ollama`, `openai`, `groq`, `together`, `openai_compatible`), OpenAlex, Crossref, arXiv, PubMed, Semantic Scholar
- **Document & Vector Pipeline:** PyMuPDF (`pymupdf`), Tesseract OCR fallback (`pytesseract` + `Pillow`), ChromaDB
- **Exports:** PDF (`fpdf2`), DOCX (`python-docx`), CSV, Excel (`openpyxl`)
- **Infrastructure:** Docker, Docker Compose, Nginx, Caddy (automatic HTTPS), PostgreSQL 16, Redis 7, MinIO

## 4. Folder Structure

```text
RearchAi/
├── backend/
│   ├── api/v1/endpoints/   # auth, health, dashboard, papers, documents, assistant, reports, library, history, templates, subscription
│   ├── core/               # config.py (env validation & aliases), security.py (Argon2, JWT, rate limiting)
│   ├── db/                 # base.py, models.py, session.py (PostgreSQL pooling / SQLite pragmas)
│   ├── migrations/         # Alembic env & versioned migrations
│   ├── schemas/            # Pydantic request/response schemas
│   ├── services/           # llama_service.py (modular LLMService), rag_service.py, pdf_service.py, storage_service.py, redis_service.py, queue_service.py, scholar_service.py, report_service.py, usage_service.py
│   ├── tests/              # pytest test suite
│   ├── main.py             # FastAPI app, structured logging, security headers, TrustedHost
│   ├── worker.py           # Persistent distributed background worker entrypoint
│   └── requirements.txt
├── frontend/
│   ├── src/                # App.jsx (lazy routes), api/client.js, components/
│   ├── tests/              # Node unit tests & Playwright E2E spec
│   ├── Dockerfile & nginx.conf
│   └── package.json
├── deploy/Caddyfile        # Automatic HTTPS reverse proxy template
├── scripts/rotate_secrets.py
├── tests/load/k6_load_test.js
├── docker-compose.yml
├── docker-compose.prod.yml
├── Dockerfile.backend
├── .env.example
├── .env.production.example
└── DEPLOYMENT.md
```

## 5. Installation Requirements

- **Local development:** Python 3.12+ (`backend\.venv-local`), Node.js 22+
- **Optional full stack:** WSL 2 + Docker Desktop / Docker Engine + Docker Compose v2
- **Optional local services:** Ollama (for local Llama models), Tesseract OCR, PostgreSQL 16, Redis 7, MinIO

## 6. Backend Setup

```powershell
Copy-Item .env.example .env
.\backend\.venv-local\Scripts\python.exe -m pip install -r backend\requirements.txt
.\backend\.venv-local\Scripts\python.exe -m alembic upgrade head
.\backend\.venv-local\Scripts\python.exe -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

Health endpoints:
- Liveness: `http://127.0.0.1:8000/api/v1/health`
- Readiness: `http://127.0.0.1:8000/api/v1/health/ready`

## 7. Frontend Setup

```powershell
npm.cmd --prefix frontend install
npm.cmd --prefix frontend run dev
```

Open `http://localhost:5173`.

## 8. Environment Configuration

Key variables (see [.env.example](.env.example) and [.env.production.example](.env.production.example)):

| Variable | Description |
|---|---|
| `APP_ENV` | `development` or `production` |
| `DATABASE_URL` | PostgreSQL URL in production, SQLite fallback locally |
| `REDIS_URL` | Optional Redis URL for caching, distributed rate limits & worker signaling |
| `LLM_PROVIDER` | `llama`, `ollama`, `openai`, `groq`, `together`, or `openai_compatible` |
| `LLM_BASE_URL` | Endpoint base URL (aliases: `LLAMA_BASE_URL`) |
| `LLM_MODEL` | Chat/completion model name (aliases: `LLAMA_MODEL`) |
| `LLM_API_KEY` | Optional API key for hosted providers (aliases: `LLAMA_API_KEY`) |
| `JWT_SECRET` | Strong 32+ char secret (aliases: `JWT_SECRET_KEY`) |
| `S3_ENDPOINT` | MinIO/S3 endpoint URL (aliases: `S3_ENDPOINT_URL`) |
| `S3_BUCKET` / `S3_ACCESS_KEY` / `S3_SECRET_KEY` / `S3_REGION` | Object storage settings |
| `ALLOWED_ORIGINS` | Allowed CORS origins (aliases: `CORS_ORIGINS`) |
| `ALLOWED_HOSTS` | Trusted `Host` headers in production |

## 9. Docker Setup

```powershell
# Core stack (frontend, backend, worker, postgres, redis, minio)
docker compose up --build -d

# Include self-hosted Ollama Llama service
docker compose --profile llama up --build -d
docker compose exec ollama ollama pull llama3.1:8b
docker compose exec ollama ollama pull nomic-embed-text
```

## 10. PostgreSQL Configuration

Set `DATABASE_URL=postgresql+psycopg://USER:PASSWORD@HOST:5432/researchai`. Connection pooling is tuned via `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, and `DB_POOL_RECYCLE_SECONDS`. Run migrations with `alembic upgrade head`.

## 11. Redis Configuration

Set `REDIS_URL=redis://HOST:6379/0`. Used for distributed rate limiting, optional caching (`cache_get`/`cache_set`), and background worker wake-up signaling. Automatically falls back to in-memory mode when unavailable.

## 12. MinIO / S3 Configuration

Set `STORAGE_BACKEND=s3`, `S3_ENDPOINT`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, and `S3_REGION`. Uploaded PDFs and generated reports are persisted outside ephemeral container storage with unique keys and path-traversal protection.

## 13. LLM Integration

ResearchAI uses a modular OpenAI-compatible provider layer (`backend/services/llama_service.py`):
- **Local Ollama:** `LLM_PROVIDER=ollama`, `LLM_BASE_URL=http://localhost:11434/v1`, `LLM_MODEL=llama3.1:8b`
- **OpenAI:** `LLM_PROVIDER=openai`, `LLM_API_KEY=<key>`, `LLM_MODEL=gpt-4o-mini`
- **Groq (Llama):** `LLM_PROVIDER=groq`, `LLM_API_KEY=<key>`, `LLM_MODEL=llama-3.3-70b-versatile`
- **Connection test:** authenticated `GET /api/v1/assistant/provider/status` and `POST /api/v1/assistant/provider/test`
- **Streaming:** authenticated `POST /api/v1/assistant/chat/stream` (Server-Sent Events)

## 14. ML Classifier Note

ResearchAI relies on LLM inference and vector retrieval (ChromaDB + deterministic lexical fallback). No independent supervised ML classifier or training dataset is required or fabricated in this project.

## 15. Testing Instructions

```powershell
.\backend\.venv-local\Scripts\python.exe -m pytest -v
node --test frontend\tests\frontend.test.mjs
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
.\backend\.venv-local\Scripts\python.exe scripts\rotate_secrets.py --audit .env .env.example .env.production.example
```

## 16. Production Deployment

See [DEPLOYMENT.md](DEPLOYMENT.md) for step-by-step instructions covering secret rotation, PostgreSQL backups/recovery, `docker-compose.prod.yml` with Caddy HTTPS/TLS, Stripe webhooks, Playwright E2E, k6 load testing, and penetration-testing checks.

## 17. Troubleshooting

- **AI returns 503:** `LLM_BASE_URL` (or `LLM_API_KEY` for OpenAI) is not set in `.env`.
- **Docker command not found:** install WSL 2 and Docker Desktop (see `DEPLOYMENT.md`).
- **Scanned PDF warning:** install Tesseract OCR (automatically included inside `Dockerfile.backend`).
- **Stripe paid checkout returns 503:** configure `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET`.
- **Database schema mismatch:** run `alembic upgrade head`.
