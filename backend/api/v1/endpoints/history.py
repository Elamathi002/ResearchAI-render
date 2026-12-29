from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models import AnalysisHistory, User
from backend.db.session import get_db

router = APIRouter()


@router.get("")
def list_history(
    q: str | None = Query(default=None),
    action_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    stmt = select(AnalysisHistory).where(AnalysisHistory.user_id == user.id)
    if action_type:
        stmt = stmt.where(AnalysisHistory.action_type == action_type)
    rows = db.scalars(stmt.order_by(AnalysisHistory.created_at.desc()).limit(limit)).all()

    if q:
        ql = q.lower().strip()
        rows = [
            r
            for r in rows
            if ql in (r.title or "").lower() or ql in (r.query_or_target or "").lower()
        ]

    return {
        "items": [
            {
                "id": r.id,
                "action_type": r.action_type,
                "title": r.title,
                "query_or_target": r.query_or_target,
                "document_ids": r.document_ids_json or [],
                "result": r.result_json or {},
                "created_at": r.created_at,
            }
            for r in rows
        ]
    }


@router.delete("/{history_id}")
def delete_history_item(
    history_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    row = db.scalar(
        select(AnalysisHistory).where(
            AnalysisHistory.id == history_id,
            AnalysisHistory.user_id == user.id,
        )
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="History record not found.")
    db.delete(row)
    db.commit()
    return {"deleted": True}


@router.delete("")
def clear_history(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.scalars(select(AnalysisHistory).where(AnalysisHistory.user_id == user.id)).all()
    for row in rows:
        db.delete(row)
    db.commit()
    return {"deleted_count": len(rows)}
