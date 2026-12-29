import hashlib
import hmac
import time
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx
import pymupdf
from sqlalchemy import select

from backend.core.config import get_settings
from backend.db.models import Subscription
from backend.db.session import SessionLocal
from backend.tests.conftest import register_and_login


def _make_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


def test_dashboard_reports_templates_and_history(client: TestClient) -> None:
    user = register_and_login(client, email="reports@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    user_id = user["user"]["id"]

    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        files={"files": ("paper.pdf", _make_pdf("Title\nAbstract\nTesting report generation."), "application/pdf")},
    )
    doc_id = up.json()["uploaded"][0]["id"]

    # Free plan allows 2 reports/month
    for fmt in ("pdf", "docx"):
        rep = client.post(
            "/api/v1/reports/generate",
            headers=headers,
            json={
                "title": f"Synthesis Report {fmt}",
                "topic": "Academic NLP",
                "format": fmt,
                "document_ids": [doc_id],
            },
        )
        assert rep.status_code == 201, rep.text
        rep_id = rep.json()["report"]["id"]
        dl = client.get(f"/api/v1/reports/{rep_id}/download", headers=headers)
        assert dl.status_code == 200
        assert len(dl.content) > 20

    # 3rd report on Free plan hits quota
    quota_res = client.post(
        "/api/v1/reports/generate",
        headers=headers,
        json={"title": "Over quota", "topic": "Academic NLP", "format": "csv", "document_ids": [doc_id]},
    )
    assert quota_res.status_code == 403

    # Upgrade to researcher plan and verify CSV + XLSX exports
    with SessionLocal() as db:
        sub = db.scalar(select(Subscription).where(Subscription.user_id == user_id))
        sub.plan = "researcher"
        db.commit()

    for fmt in ("csv", "xlsx"):
        rep = client.post(
            "/api/v1/reports/generate",
            headers=headers,
            json={
                "title": f"Synthesis Report {fmt}",
                "topic": "Academic NLP",
                "format": fmt,
                "document_ids": [doc_id],
            },
        )
        assert rep.status_code == 201, rep.text
        rep_id = rep.json()["report"]["id"]
        dl = client.get(f"/api/v1/reports/{rep_id}/download", headers=headers)
        assert dl.status_code == 200
        assert len(dl.content) > 20

    # Templates seeded (14)
    tpl_res = client.get("/api/v1/templates", headers=headers)
    assert tpl_res.status_code == 200
    assert len(tpl_res.json()["templates"]) == 14

    # Dashboard reflects uploaded paper & generated reports
    dash = client.get("/api/v1/dashboard", headers=headers)
    assert dash.status_code == 200
    stats = dash.json()["statistics"]
    assert stats["total_papers_uploaded"] == 1
    assert stats["reports_generated"] == 4

    # History recorded
    hist = client.get("/api/v1/history", headers=headers)
    assert hist.status_code == 200
    assert len(hist.json()["items"]) >= 5


def test_subscription_and_signed_webhook(client: TestClient, monkeypatch) -> None:
    user = register_and_login(client, email="billing@uni.edu")
    headers = {"Authorization": f"Bearer {user['access_token']}"}
    user_id = user["user"]["id"]

    # Paid checkout blocked when Stripe secret is not configured
    paid = client.post(
        "/api/v1/subscription/checkout",
        headers=headers,
        json={"plan": "researcher"},
    )
    assert paid.status_code == 503

    monkeypatch.setenv("STRIPE_SECRET_KEY", "sk_test_researchai")
    monkeypatch.setenv("STRIPE_WEBHOOK_SECRET", "whsec_test_secret")
    get_settings.cache_clear()
    plans = client.get("/api/v1/subscription", headers=headers).json()["plans"]
    assert {
        plan: plans[plan]["price_monthly_inr"]
        for plan in ("free", "student", "researcher", "institutional")
    } == {
        "free": 0,
        "student": 99,
        "researcher": 399,
        "institutional": 599,
    }

    stripe_request = AsyncMock(
        return_value=httpx.Response(
            200,
            json={"url": "https://checkout.stripe.test/session", "id": "cs_test"},
        )
    )
    with patch("backend.api.v1.endpoints.subscription.httpx.AsyncClient.post", new=stripe_request):
        checkout = client.post(
            "/api/v1/subscription/checkout",
            headers=headers,
            json={"plan": "researcher"},
        )
    assert checkout.status_code == 200
    stripe_data = stripe_request.await_args.kwargs["data"]
    assert stripe_data["line_items[0][price_data][currency]"] == "inr"
    assert stripe_data["line_items[0][price_data][unit_amount]"] == "39900"

    # Webhook signature verification
    event_body = (
        f'{{"type":"checkout.session.completed","data":{{"object":{{"id":"cs_1","customer":"cus_1","subscription":"sub_1","amount_total":39900,"currency":"inr","metadata":{{"user_id":"{user_id}","plan":"researcher"}}}}}}}}'
    ).encode("utf-8")

    # Invalid signature rejected
    bad_wh = client.post(
        "/api/v1/subscription/webhook",
        content=event_body,
        headers={"stripe-signature": "t=123,v1=invalid"},
    )
    assert bad_wh.status_code == 400

    # Valid signature upgrades plan
    ts = str(int(time.time()))
    sig = hmac.new(b"whsec_test_secret", f"{ts}.".encode("utf-8") + event_body, hashlib.sha256).hexdigest()
    ok_wh = client.post(
        "/api/v1/subscription/webhook",
        content=event_body,
        headers={"stripe-signature": f"t={ts},v1={sig}"},
    )
    assert ok_wh.status_code == 200

    sub_status = client.get("/api/v1/subscription", headers=headers)
    assert sub_status.status_code == 200
    assert sub_status.json()["current_plan"] == "researcher"
