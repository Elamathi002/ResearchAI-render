from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import utcnow
from backend.db.models import AnalysisHistory, Document, Subscription, UsageRecord

PLAN_DEFINITIONS = {
    "free": {
        "name": "Free",
        "price_monthly_inr": 0,
        "limits": {
            "uploads_per_month": 5,
            "ai_questions_per_month": 25,
            "reports_per_month": 2,
            "max_compare_papers": 2,
        },
        "features": [
            "Up to 5 PDF uploads per month",
            "25 AI research questions per month",
            "Basic paper summaries & OpenAlex discovery",
            "Personal research library & history",
        ],
    },
    "student": {
        "name": "Student",
        "price_monthly_inr": 99,
        "limits": {
            "uploads_per_month": 30,
            "ai_questions_per_month": 200,
            "reports_per_month": 15,
            "max_compare_papers": 4,
        },
        "features": [
            "Up to 30 PDF uploads per month",
            "200 AI research questions per month",
            "Multi-paper comparison & research gap detection",
            "PDF & DOCX academic report generation",
        ],
    },
    "researcher": {
        "name": "Researcher",
        "price_monthly_inr": 399,
        "limits": {
            "uploads_per_month": 150,
            "ai_questions_per_month": 1000,
            "reports_per_month": 60,
            "max_compare_papers": 8,
        },
        "features": [
            "Up to 150 PDF uploads per month",
            "1,000 AI research questions per month",
            "Full semantic similarity & gap matrices",
            "PDF, DOCX, CSV & Excel exports",
        ],
    },
    "institutional": {
        "name": "Institutional",
        "price_monthly_inr": 599,
        "limits": {
            "uploads_per_month": 1000,
            "ai_questions_per_month": 5000,
            "reports_per_month": 500,
            "max_compare_papers": 15,
        },
        "features": [
            "Organization-scale document library",
            "Shared research projects & team workflows",
            "Dedicated usage quotas & audit controls",
            "All export formats & priority support",
        ],
    },
}


def current_period_month() -> str:
    return utcnow().strftime("%Y-%m")


def get_user_plan(db: Session, user_id: str) -> Subscription:
    sub = db.scalar(
        select(Subscription)
        .where(Subscription.user_id == user_id)
        .order_by(Subscription.created_at.desc())
    )
    if not sub:
        sub = Subscription(user_id=user_id, plan="free", status="active", provider="internal")
        db.add(sub)
        db.flush()
    return sub


def get_usage_map(db: Session, user_id: str) -> dict[str, int]:
    month = current_period_month()
    rows = db.scalars(
        select(UsageRecord).where(
            UsageRecord.user_id == user_id,
            UsageRecord.period_month == month,
        )
    ).all()
    return {row.action: row.count for row in rows}


def check_and_increment_usage(db: Session, user_id: str, action: str, limit_key: str) -> None:
    sub = get_user_plan(db, user_id)
    plan_cfg = PLAN_DEFINITIONS.get(sub.plan, PLAN_DEFINITIONS["free"])
    max_allowed = plan_cfg["limits"].get(limit_key, 100)

    month = current_period_month()
    record = db.scalar(
        select(UsageRecord).where(
            UsageRecord.user_id == user_id,
            UsageRecord.action == action,
            UsageRecord.period_month == month,
        )
    )
    current = record.count if record else 0
    if current >= max_allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Monthly quota reached for {action} on the {plan_cfg['name']} plan ({current}/{max_allowed}).",
        )

    if not record:
        record = UsageRecord(user_id=user_id, action=action, period_month=month, count=1)
        db.add(record)
    else:
        record.count += 1


def record_history(
    db: Session,
    *,
    user_id: str,
    action_type: str,
    title: str,
    query_or_target: str | None = None,
    document_ids: list[str] | None = None,
    result: dict | None = None,
) -> AnalysisHistory:
    entry = AnalysisHistory(
        user_id=user_id,
        action_type=action_type,
        title=title[:240],
        query_or_target=query_or_target[:500] if query_or_target else None,
        document_ids_json=document_ids or [],
        result_json=result or {},
    )
    db.add(entry)
    return entry


def count_user_documents(db: Session, user_id: str) -> int:
    return len(db.scalars(select(Document.id).where(Document.user_id == user_id)).all())
