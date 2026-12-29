from datetime import datetime, timezone
import hashlib
import hmac
import json
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import get_current_user
from backend.db.models import Payment, StripeWebhookEvent, Subscription, User
from backend.db.session import get_db
from backend.schemas.research import CheckoutRequest
from backend.services.usage_service import PLAN_DEFINITIONS, get_usage_map, get_user_plan

router = APIRouter()


def _ts_to_datetime(unix_ts: int | float | None) -> datetime | None:
    if not unix_ts:
        return None
    try:
        return datetime.fromtimestamp(float(unix_ts), tz=timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _find_subscription(db: Session, *, subscription_id: str | None = None, customer_id: str | None = None) -> Subscription | None:
    if subscription_id:
        sub = db.scalar(
            select(Subscription).where(Subscription.external_subscription_id == subscription_id)
        )
        if sub:
            return sub
    if customer_id:
        return db.scalar(
            select(Subscription)
            .where(Subscription.external_customer_id == customer_id)
            .order_by(Subscription.created_at.desc())
        )
    return None


def _record_payment_once(
    db: Session,
    *,
    user_id: str,
    subscription_id: str | None,
    amount_cents: int,
    currency: str,
    status_value: str,
    external_payment_id: str | None,
) -> None:
    if external_payment_id:
        existing = db.scalar(
            select(Payment).where(Payment.external_payment_id == external_payment_id)
        )
        if existing:
            existing.status = status_value
            return
    db.add(
        Payment(
            user_id=user_id,
            subscription_id=subscription_id,
            amount_cents=amount_cents,
            currency=currency.lower(),
            status=status_value,
            provider="stripe",
            external_payment_id=external_payment_id,
        )
    )


@router.get("")
def get_subscription(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    sub = get_user_plan(db, user.id)
    usage_map = get_usage_map(db, user.id)
    payments = db.scalars(
        select(Payment).where(Payment.user_id == user.id).order_by(Payment.created_at.desc()).limit(10)
    ).all()

    return {
        "current_plan": sub.plan,
        "status": sub.status,
        "provider": sub.provider,
        "current_period_end": sub.current_period_end,
        "payments_configured": bool((settings.stripe_secret_key or "").strip()),
        "usage": usage_map,
        "plans": PLAN_DEFINITIONS,
        "payments": [
            {
                "id": p.id,
                "amount_cents": p.amount_cents,
                "currency": p.currency,
                "status": p.status,
                "created_at": p.created_at,
            }
            for p in payments
        ],
    }


@router.post("/checkout")
async def create_checkout(
    payload: CheckoutRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    sub = get_user_plan(db, user.id)

    if payload.plan == "free":
        if sub.provider == "stripe" and sub.external_subscription_id:
            stripe_key = (settings.stripe_secret_key or "").strip()
            if stripe_key:
                async with httpx.AsyncClient(timeout=20.0) as client:
                    cancel_resp = await client.delete(
                        f"https://api.stripe.com/v1/subscriptions/{sub.external_subscription_id}",
                        auth=(stripe_key, ""),
                    )
                if cancel_resp.status_code >= 400 and cancel_resp.status_code != 404:
                    raise HTTPException(
                        status_code=status.HTTP_502_BAD_GATEWAY,
                        detail="Unable to cancel existing Stripe subscription before downgrading.",
                    )
        sub.plan = "free"
        sub.status = "active"
        sub.provider = "internal"
        sub.external_subscription_id = None
        sub.current_period_end = None
        db.commit()
        return {"plan": "free", "status": "active", "checkout_url": None}

    stripe_key = (settings.stripe_secret_key or "").strip()
    if not stripe_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Paid plan checkout requires Stripe credentials (STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET). "
                "Paid upgrades are disabled until real payment credentials are configured."
            ),
        )

    plan_cfg = PLAN_DEFINITIONS[payload.plan]
    amount_paise = int(plan_cfg["price_monthly_inr"] * 100)
    origin = (settings.frontend_public_url or "").rstrip("/") or (
        settings.cors_origins[0] if settings.cors_origins else "http://127.0.0.1:8000"
    )

    form_data = {
        "mode": "subscription",
        "success_url": f"{origin}/?checkout=success",
        "cancel_url": f"{origin}/?checkout=cancelled",
        "customer_email": user.email,
        "metadata[user_id]": user.id,
        "metadata[plan]": payload.plan,
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": "inr",
        "line_items[0][price_data][unit_amount]": str(amount_paise),
        "line_items[0][price_data][recurring][interval]": "month",
        "line_items[0][price_data][product_data][name]": f"ResearchAI {plan_cfg['name']} Plan",
    }

    async with httpx.AsyncClient(timeout=20.0) as client:
        resp = await client.post(
            "https://api.stripe.com/v1/checkout/sessions",
            auth=(stripe_key, ""),
            data=form_data,
        )
    if resp.status_code >= 400:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to create payment checkout session with Stripe.",
        )

    data = resp.json()
    return {
        "plan": payload.plan,
        "checkout_url": data.get("url"),
        "session_id": data.get("id"),
    }


@router.post("/cancel")
async def cancel_subscription(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    sub = get_user_plan(db, user.id)

    if sub.plan == "free":
        return {"plan": "free", "status": sub.status, "canceled": False}

    if sub.provider == "stripe" and sub.external_subscription_id:
        stripe_key = (settings.stripe_secret_key or "").strip()
        if not stripe_key:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Stripe credentials are required to cancel a Stripe-managed subscription.",
            )
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.delete(
                f"https://api.stripe.com/v1/subscriptions/{sub.external_subscription_id}",
                auth=(stripe_key, ""),
            )
        if resp.status_code >= 400 and resp.status_code != 404:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Failed to cancel subscription with Stripe.",
            )

    sub.plan = "free"
    sub.status = "canceled"
    sub.external_subscription_id = None
    sub.current_period_end = None
    db.commit()
    return {"plan": sub.plan, "status": sub.status, "canceled": True}


def _verify_stripe_signature(
    payload_bytes: bytes,
    sig_header: str,
    secret: str,
    *,
    tolerance_seconds: int = 300,
) -> bool:
    parts: dict[str, list[str]] = {}
    for item in sig_header.split(","):
        if "=" in item:
            k, v = item.split("=", 1)
            parts.setdefault(k.strip(), []).append(v.strip())
    timestamp_raw = (parts.get("t") or [None])[0]
    signatures = parts.get("v1") or []
    if not timestamp_raw or not signatures:
        return False
    try:
        timestamp = int(timestamp_raw)
    except ValueError:
        return False
    if tolerance_seconds > 0 and abs(int(time.time()) - timestamp) > tolerance_seconds:
        return False

    signed_payload = f"{timestamp_raw}.".encode("utf-8") + payload_bytes
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    return any(hmac.compare_digest(expected, sig) for sig in signatures)


@router.post("/webhook")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    secret = (settings.stripe_webhook_secret or "").strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Stripe webhook secret is not configured.",
        )

    raw_body = await request.body()
    sig_header = request.headers.get("stripe-signature", "")
    if not _verify_stripe_signature(
        raw_body,
        sig_header,
        secret,
        tolerance_seconds=settings.stripe_webhook_tolerance_seconds,
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid webhook signature.",
        )

    try:
        event = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON webhook payload.",
        ) from exc

    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    obj = (event.get("data") or {}).get("object") or {}

    if event_id:
        already = db.scalar(
            select(StripeWebhookEvent).where(StripeWebhookEvent.event_id == event_id)
        )
        if already:
            return {"received": True, "duplicate": True}

    if event_type == "checkout.session.completed":
        meta = obj.get("metadata") or {}
        user_id = meta.get("user_id")
        plan = meta.get("plan")
        if user_id and plan in PLAN_DEFINITIONS:
            sub = get_user_plan(db, user_id)
            sub.plan = plan
            sub.status = "active"
            sub.provider = "stripe"
            sub.external_customer_id = obj.get("customer") or sub.external_customer_id
            sub.external_subscription_id = obj.get("subscription") or sub.external_subscription_id
            _record_payment_once(
                db,
                user_id=user_id,
                subscription_id=sub.id,
                amount_cents=int(obj.get("amount_total") or 0),
                currency=str(obj.get("currency") or "inr"),
                status_value="paid",
                external_payment_id=obj.get("payment_intent") or obj.get("id"),
            )

    elif event_type == "invoice.payment_succeeded":
        sub = _find_subscription(
            db,
            subscription_id=obj.get("subscription"),
            customer_id=obj.get("customer"),
        )
        if sub:
            sub.status = "active"
            period_end = obj.get("period_end")
            if not period_end:
                lines = (obj.get("lines") or {}).get("data") or []
                if lines:
                    period_end = ((lines[0].get("period") or {}).get("end"))
            dt_end = _ts_to_datetime(period_end)
            if dt_end:
                sub.current_period_end = dt_end
            _record_payment_once(
                db,
                user_id=sub.user_id,
                subscription_id=sub.id,
                amount_cents=int(obj.get("amount_paid") or obj.get("amount_due") or 0),
                currency=str(obj.get("currency") or "inr"),
                status_value="paid",
                external_payment_id=obj.get("payment_intent") or obj.get("id"),
            )

    elif event_type == "invoice.payment_failed":
        sub = _find_subscription(
            db,
            subscription_id=obj.get("subscription"),
            customer_id=obj.get("customer"),
        )
        if sub:
            sub.status = "past_due"
            _record_payment_once(
                db,
                user_id=sub.user_id,
                subscription_id=sub.id,
                amount_cents=int(obj.get("amount_due") or 0),
                currency=str(obj.get("currency") or "inr"),
                status_value="failed",
                external_payment_id=obj.get("payment_intent") or obj.get("id"),
            )

    elif event_type == "customer.subscription.updated":
        sub = _find_subscription(
            db,
            subscription_id=obj.get("id"),
            customer_id=obj.get("customer"),
        )
        if sub:
            new_status = str(obj.get("status") or sub.status)
            if new_status in ("active", "trialing", "past_due", "unpaid", "canceled", "incomplete"):
                sub.status = new_status
            dt_end = _ts_to_datetime(obj.get("current_period_end"))
            if dt_end:
                sub.current_period_end = dt_end
            if new_status in ("canceled", "unpaid"):
                sub.plan = "free"

    elif event_type == "customer.subscription.deleted":
        sub = _find_subscription(
            db,
            subscription_id=obj.get("id"),
            customer_id=obj.get("customer"),
        )
        if sub:
            sub.status = "canceled"
            sub.plan = "free"
            sub.external_subscription_id = None
            sub.current_period_end = None

    if event_id:
        db.add(StripeWebhookEvent(event_id=event_id, event_type=event_type))
    db.commit()
    return {"received": True, "event_type": event_type}
