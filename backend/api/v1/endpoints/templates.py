from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models import Template, User, UserTemplate
from backend.db.session import get_db
from backend.schemas.research import UserTemplateSaveRequest
from backend.services.usage_service import record_history

router = APIRouter()


@router.get("")
def list_templates(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    system_templates = db.scalars(select(Template).order_by(Template.category, Template.name)).all()
    saved_templates = db.scalars(
        select(UserTemplate)
        .where(UserTemplate.user_id == user.id)
        .order_by(UserTemplate.updated_at.desc())
    ).all()

    return {
        "templates": [
            {
                "id": t.id,
                "slug": t.slug,
                "name": t.name,
                "category": t.category,
                "description": t.description,
                "structure": t.structure_json,
            }
            for t in system_templates
        ],
        "user_templates": [
            {
                "id": ut.id,
                "template_id": ut.template_id,
                "title": ut.title,
                "content": ut.content_json,
                "created_at": ut.created_at,
                "updated_at": ut.updated_at,
            }
            for ut in saved_templates
        ],
    }


@router.post("/user", status_code=status.HTTP_201_CREATED)
def save_user_template(
    payload: UserTemplateSaveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    item = UserTemplate(
        user_id=user.id,
        template_id=payload.template_id,
        title=payload.title.strip(),
        content_json={"sections": payload.sections},
    )
    db.add(item)
    record_history(
        db,
        user_id=user.id,
        action_type="template_used",
        title=f"Saved template draft: {item.title[:160]}",
    )
    db.commit()
    db.refresh(item)
    return {
        "user_template": {
            "id": item.id,
            "template_id": item.template_id,
            "title": item.title,
            "content": item.content_json,
            "created_at": item.created_at,
            "updated_at": item.updated_at,
        }
    }


@router.delete("/user/{user_template_id}")
def delete_user_template(
    user_template_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    item = db.scalar(
        select(UserTemplate).where(
            UserTemplate.id == user_template_id,
            UserTemplate.user_id == user.id,
        )
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Template draft not found.")
    db.delete(item)
    db.commit()
    return {"deleted": True}
