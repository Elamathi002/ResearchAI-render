# ResearchAI Production Deployment & Verification Runbook

This guide covers the infrastructure and verification steps that require WSL/Docker, live cloud services, or external credentials.

## 1. Secret Rotation (Immediate Action Required)

A literal legacy API key was previously present in `.env.example` and has been removed (ResearchAI now uses Llama via `LLAMA_BASE_URL` / optional `LLAMA_API_KEY`).

1. If you previously used that legacy key, revoke it in Google AI Studio.
2. Generate strong secrets for production:
   ```powershell
   python scripts/rotate_secrets.py --print
   ```
3. Audit `.env` files before deploying:
   ```powershell
   python scripts/rotate_secrets.py --audit .env .env.example .env.production.example
   ```

## 2. WSL & Docker Setup (Windows)

On this machine, WSL and Docker are not yet installed. From an elevated PowerShell:

```powershell
wsl --install
# Reboot when prompted, then install Docker Desktop with WSL 2 backend enabled.
docker version
docker compose version
```

## 3. Build & Run Full Stack Locally

```powershell
Copy-Item .env.example .env
# Edit .env with your LLAMA_BASE_URL (or use --profile llama for Ollama) and strong JWT_SECRET_KEY
docker compose --profile llama up --build -d
# Pull models into the Ollama container:
docker compose exec ollama ollama pull llama3.1:8b
docker compose exec ollama ollama pull nomic-embed-text
docker compose ps
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health/ready
```

Check individual services:
- **PostgreSQL + Alembic migrations**: `docker compose logs backend`
- **Redis**: `docker compose exec redis redis-cli ping`
- **MinIO Console**: `http://127.0.0.1:9001`
- **Tesseract OCR**: `docker compose exec backend tesseract --version`
- **Multi-instance scaling**: `docker compose up -d --scale backend=2 --scale worker=2`
  *(Note: for multi-host scaling, move ChromaDB to Chroma server mode `HttpClient` rather than a shared local volume.)*

## 4. Stripe Test Checkout, Renewal, Cancellation & Failed-Payment Verification

```powershell
stripe login
stripe listen --forward-to http://127.0.0.1:8000/api/v1/subscription/webhook
# Copy the whsec_... printed by stripe listen into STRIPE_WEBHOOK_SECRET in .env
# Trigger lifecycle events:
stripe trigger checkout.session.completed
stripe trigger invoice.payment_succeeded
stripe trigger invoice.payment_failed
stripe trigger customer.subscription.updated
stripe trigger customer.subscription.deleted
```

## 5. Full Playwright E2E Workflow

```powershell
npm --prefix frontend install -D @playwright/test
npx --prefix frontend playwright install chromium
npx --prefix frontend playwright test
```

## 6. Public Hosting, Custom Domain & HTTPS

1. Provision a Linux VM (or container platform) and point DNS `A`/`AAAA` records for your domain to its public IP.
2. Copy `.env.production.example` to `.env`, set `DOMAIN`, `ACME_EMAIL`, `CORS_ORIGINS=https://your-domain.com`, `FRONTEND_PUBLIC_URL=https://your-domain.com`, and all rotated secrets.
3. Start production stack with automatic Let's Encrypt TLS via Caddy:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml up --build -d
   ```
4. Validate CORS and HTTPS headers:
   ```bash
   curl -i -X OPTIONS https://your-domain.com/api/v1/health \
     -H "Origin: https://evil.example" \
     -H "Access-Control-Request-Method: GET"
   ```

## 7. Load Testing & Penetration Testing

Run k6 against staging/production (with explicit authorization):
```bash
k6 run -e BASE_URL=https://your-domain.com -e TEST_EMAIL=... -e TEST_PASSWORD=... tests/load/k6_load_test.js
```

Final penetration testing checklist:
- Confirm `APP_ENV=production` disables `/docs` and `/redoc`.
- Confirm HSTS, CSP, `X-Frame-Options: DENY`, and `X-Content-Type-Options: nosniff`.
- Verify unauthorized cross-tenant access returns `404` across `/documents`, `/reports`, `/assistant/conversations`.
- Verify Stripe webhook rejects invalid signatures and stale timestamps (`400`).
- Verify Redis-backed rate limits trigger `429` across multiple backend replicas.
- Run `npm --prefix frontend audit` and `pip-audit -r backend/requirements.txt` after every dependency update.
