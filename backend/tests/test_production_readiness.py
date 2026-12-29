from datetime import timedelta
import hashlib
import hmac
import json
import time
from unittest.mock import patch

from fastapi.testclient import TestClient
import pymupdf
import pytest
from sqlalchemy import select

from backend.core.config import Settings, get_settings
from backend.core.security import utcnow
from backend.db.models import BackgroundJob, Payment, Subscription
from backend.db.session import SessionLocal
from backend.services.queue_service import (
    claim_next_job,
    enqueue_job,
    execute_job,
    recover_stale_jobs,
)
from backend.services.storage_service import StorageService
from backend.tests.conftest import register_and_login


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def _sign_stripe(body: bytes, secret: str, ts: int | None = None) -> str:
    timestamp = ts if ts is not None else int(time.time())
    sig = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("utf-8") + body, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={sig}"


def test_production_config_validation_rejects_weak_secrets_and_wildcard_cors() -> None:
    bad = Settings(
        app_env="production",
        jwt_secret_key="change-me-in-production-researchai-jwt-secret-key",
        cors_origins=["*"],
        database_url="sqlite:///./storage/prod.db",
    )
    with pytest.raises(RuntimeError) as exc:
        bad.validate_production_config()
    msg = str(exc.value)
    assert "JWT_SECRET_KEY" in msg
    assert "CORS_ORIGINS" in msg
    assert "SQLite" in msg

    good = Settings(
        app_env="production",
        jwt_secret_key="A" * 48,
        cors_origins="https://app.example.com,https://admin.example.com",
        database_url="postgresql+psycopg://u:p@db:5432/researchai",
        stripe_secret_key="sk_test_example",
        stripe_webhook_secret="whsec_example",
    )
    assert good.cors_origins == ["https://app.example.com", "https://admin.example.com"]
    warnings = good.validate_production_config()
    assert isinstance(warnings, list)


def test_security_headers_and_readiness_endpoint(client: TestClient) -> None:
    res = client.get("/api/v1/health/ready")
    assert res.status_code == 200
    body = res.json()
    assert body["checks"]["database"]["ok"] is True
    assert body["checks"]["storage"]["ok"] is True
    assert "ocr" in body["checks"]
    assert "queue" in body["checks"]
    assert res.headers.get("X-Content-Type-Options") == "nosniff"
    assert res.headers.get("X-Frame-Options") == "DENY"
    assert res.headers.get("Content-Security-Policy")


def test_local_storage_blocks_path_traversal(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("STORAGE_BACKEND", "local")
    monkeypatch.setenv("UPLOAD_DIRECTORY", str(tmp_path / "uploads"))
    monkeypatch.setenv("REPORTS_DIRECTORY", str(tmp_path / "reports"))
    get_settings.cache_clear()

    svc = StorageService()
    with pytest.raises(ValueError):
        svc.save_bytes(category="uploads", key="../../escape.pdf", data=b"%PDF-1.4 test")


def test_async_worker_queue_processes_uploaded_pdf(client: TestClient, monkeypatch) -> None:
    monkeypatch.setenv("ASYNC_UPLOAD_PROCESSING", "true")
    get_settings.cache_clear()

    user = register_and_login(client, email="worker@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={
            "files": (
                "queued.pdf",
                _make_pdf(
                    "Abstract\nQueued worker processing test verifying persistent distributed background job extraction and vector indexing."
                ),
                "application/pdf",
            )
        },
    )
    assert up.status_code == 201, up.text
    item = up.json()["uploaded"][0]
    assert item["status"] == "queued"
    job_id = item["job_id"]
    doc_id = item["id"]

    with SessionLocal() as db:
        job = claim_next_job(db, worker_id="test-worker:1")
        assert job is not None
        assert job.id == job_id
        # Second worker cannot double-claim
        assert claim_next_job(db, worker_id="test-worker:2") is None
        finished = execute_job(db, job)
        assert finished.status == "completed"

    doc_status = client.get(f"/api/v1/documents/{doc_id}/status", headers=headers)
    assert doc_status.status_code == 200
    assert doc_status.json()["status"] == "ready"
    assert doc_status.json()["page_count"] == 1

    job_status = client.get(f"/api/v1/documents/jobs/{job_id}", headers=headers)
    assert job_status.status_code == 200
    assert job_status.json()["job"]["status"] == "completed"


def test_recover_stale_jobs() -> None:
    with SessionLocal() as db:
        job = enqueue_job(db, user_id=None, job_type="process_document", payload={"document_id": "missing"})
        job.status = "running"
        job.attempts = 1
        job.started_at = utcnow() - timedelta(minutes=30)
        db.commit()

        recovered = recover_stale_jobs(db, stale_after_minutes=15)
        assert recovered == 1
        refreshed = db.get(BackgroundJob, job.id)
        assert refreshed.status == "queued"


def test_stripe_lifecycle_renewal_failed_cancel_and_replay_protection(client: TestClient, monkeypatch) -> None:
    secret = "whsec_lifecycle_test_secret"
    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_lifecycle")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("STRIPE_WEBHOOK_TOLERANCE_SECONDS", "300")
    get_settings.cache_clear()

    user = register_and_login(client, email="lifecycle@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    user_id = user["user"]["id"]

    def send_event(event: dict, ts: int | None = None):
        raw = json.dumps(event).encode("utf-8")
        return client.post(
            "/api/v1/subscription/webhook",
            content=raw,
            headers={"stripe-signature": _sign_stripe(raw, secret, ts=ts)},
        )

    # Stale timestamp rejected (replay protection)
    stale = send_event(
        {"id": "evt_stale", "type": "checkout.session.completed", "data": {"object": {}}},
        ts=int(time.time()) - 9999,
    )
    assert stale.status_code == 400

    # Initial checkout completed
    checkout_evt = {
        "id": "evt_checkout_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_1",
                "customer": "cus_life",
                "subscription": "sub_life",
                "payment_intent": "pi_1",
                "amount_total": 39900,
                "currency": "inr",
                "metadata": {"user_id": user_id, "plan": "researcher"},
            }
        },
    }
    assert send_event(checkout_evt).status_code == 200
    # Duplicate delivery ignored idempotently
    dup = send_event(checkout_evt)
    assert dup.status_code == 200
    assert dup.json().get("duplicate") is True

    # Renewal succeeds
    period_end = int(time.time()) + 30 * 86400
    assert send_event(
        {
            "id": "evt_renew_1",
            "type": "invoice.payment_succeeded",
            "data": {
                "object": {
                    "id": "in_1",
                    "customer": "cus_life",
                    "subscription": "sub_life",
                    "payment_intent": "pi_2",
                    "amount_paid": 39900,
                    "currency": "inr",
                    "period_end": period_end,
                }
            },
        }
    ).status_code == 200

    # Failed payment sets past_due
    assert send_event(
        {
            "id": "evt_fail_1",
            "type": "invoice.payment_failed",
            "data": {
                "object": {
                    "id": "in_2",
                    "customer": "cus_life",
                    "subscription": "sub_life",
                    "payment_intent": "pi_3",
                    "amount_due": 39900,
                    "currency": "inr",
                }
            },
        }
    ).status_code == 200
    sub_after_fail = client.get("/api/v1/subscription", headers=headers).json()
    assert sub_after_fail["status"] == "past_due"

    # Cancellation downgrades to free
    assert send_event(
        {
            "id": "evt_del_1",
            "type": "customer.subscription.deleted",
            "data": {"object": {"id": "sub_life", "customer": "cus_life"}},
        }
    ).status_code == 200
    sub_after_cancel = client.get("/api/v1/subscription", headers=headers).json()
    assert sub_after_cancel["current_plan"] == "free"
    assert sub_after_cancel["status"] == "canceled"

    with SessionLocal() as db:
        payments = db.scalars(select(Payment).where(Payment.user_id == user_id)).all()
        assert len(payments) == 3
        assert {p.status for p in payments} == {"paid", "failed"}
        sub = db.scalar(select(Subscription).where(Subscription.user_id == user_id))
        assert sub.external_subscription_id is None


def test_scanned_pdf_warns_gracefully_when_ocr_unavailable(client: TestClient) -> None:
    user = register_and_login(client, email="ocr@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    blank_pdf = _make_pdf("")

    with patch("backend.services.pdf_service.is_ocr_available", return_value=False):
        up = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            files={"files": ("scan.pdf", blank_pdf, "application/pdf")},
        )
    assert up.status_code == 201
    doc = up.json()["uploaded"][0]
    assert doc["status"] == "scanned_warning"
    assert "OCR" in (doc["error_message"] or "")


def test_modular_llm_provider_openai_retries_and_streaming(client: TestClient, monkeypatch) -> None:
    from unittest.mock import AsyncMock
    import httpx

    user = register_and_login(client, email="llm-provider@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}

    # Check alias env vars (ALLOWED_ORIGINS, JWT_SECRET, S3_ENDPOINT) via isolated Settings load
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://app.example.com")
    monkeypatch.setenv("S3_ENDPOINT", "http://minio:9000")
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("JWT_SECRET", "Z" * 48)
    alias_cfg = Settings()
    assert alias_cfg.cors_origins == ["https://app.example.com"]
    assert alias_cfg.jwt_secret_key == "Z" * 48
    assert alias_cfg.s3_endpoint_url == "http://minio:9000"

    # Restore test JWT secret before hitting authenticated endpoints
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-secret-key-at-least-32-characters-long")
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_API_KEY", "sk_test_mock_openai_key")
    monkeypatch.setenv("LLM_MODEL", "gpt-4o-mini")
    monkeypatch.setenv("LLM_MAX_RETRIES", "1")
    get_settings.cache_clear()

    status_res = client.get("/api/v1/assistant/provider/status", headers=headers)
    assert status_res.status_code == 200
    meta = status_res.json()
    assert meta["provider"] == "openai"
    assert meta["configured"] is True
    assert meta["model"] == "gpt-4o-mini"
    assert "api_key" not in meta  # Never expose raw API key

    # Retry once on transient 503 then succeed
    mock_post = AsyncMock(
        side_effect=[
            httpx.Response(503, json={"error": "overloaded"}),
            httpx.Response(200, json={"choices": [{"message": {"content": "OK"}}]}),
        ]
    )
    with patch("backend.services.llama_service.httpx.AsyncClient.post", new=mock_post):
        test_res = client.post("/api/v1/assistant/provider/test", headers=headers)
    assert test_res.status_code == 200
    assert test_res.json()["ok"] is True
    assert mock_post.await_count == 2

    # Request ID header present on responses
    health_res = client.get("/api/v1/health")
    assert health_res.status_code == 200
    assert health_res.headers.get("X-Request-ID")
    get_settings.cache_clear()
