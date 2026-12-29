from collections import Counter

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models import (
    AnalysisHistory,
    Conversation,
    Document,
    GeneratedReport,
    ResearchProject,
    SavedPaper,
    User,
)
from backend.db.session import get_db
from backend.services.llama_service import llama_service
from backend.services.usage_service import PLAN_DEFINITIONS, get_usage_map, get_user_plan

router = APIRouter()


@router.get("")
def get_dashboard(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = db.scalars(
        select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc())
    ).all()
    saved_papers = db.scalars(
        select(SavedPaper).where(SavedPaper.user_id == user.id).order_by(SavedPaper.created_at.desc())
    ).all()
    conversations = db.scalars(
        select(Conversation).where(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc())
    ).all()
    reports = db.scalars(
        select(GeneratedReport)
        .where(GeneratedReport.user_id == user.id)
        .order_by(GeneratedReport.created_at.desc())
    ).all()
    history = db.scalars(
        select(AnalysisHistory)
        .where(AnalysisHistory.user_id == user.id)
        .order_by(AnalysisHistory.created_at.desc())
        .limit(20)
    ).all()
    projects = db.scalars(
        select(ResearchProject)
        .where(ResearchProject.user_id == user.id)
        .order_by(ResearchProject.created_at.desc())
    ).all()

    sub = get_user_plan(db, user.id)
    plan_cfg = PLAN_DEFINITIONS.get(sub.plan, PLAN_DEFINITIONS["free"])
    usage_map = get_usage_map(db, user.id)

    analyzed_actions = {"summarization", "extraction", "comparison", "similarity", "research_gaps"}
    all_analysis_rows = db.scalars(
        select(AnalysisHistory).where(AnalysisHistory.user_id == user.id)
    ).all()
    analyzed_doc_ids = set()
    for row in all_analysis_rows:
        if row.action_type in analyzed_actions:
            for d_id in row.document_ids_json or []:
                analyzed_doc_ids.add(d_id)

    # Charts from actual user data
    activity_counts = Counter(row.created_at.strftime("%Y-%m-%d") for row in all_analysis_rows)
    year_counts = Counter()
    topic_counts = Counter()
    status_counts = Counter()

    for doc in docs:
        status_counts[doc.status] += 1
        meta = doc.doc_metadata
        if meta:
            if meta.year:
                year_counts[str(meta.year)] += 1
            for kw in meta.keywords_json or []:
                topic_counts[kw] += 1

    for sp in saved_papers:
        p = sp.paper
        if p.publication_year:
            year_counts[str(p.publication_year)] += 1
        for topic in p.topics_json or []:
            topic_counts[topic] += 1

    return {
        "user": {
            "id": user.id,
            "full_name": user.full_name,
            "email": user.email,
            "plan": sub.plan,
            "is_verified": user.is_verified,
        },
        "ai_configured": llama_service.is_configured(),
        "ai_provider": "llama",
        "statistics": {
            "total_papers_uploaded": len(docs),
            "papers_analyzed": len(analyzed_doc_ids),
            "saved_research_papers": len(saved_papers),
            "ai_conversations": len(conversations),
            "reports_generated": len(reports),
        },
        "usage": {
            "plan": sub.plan,
            "plan_name": plan_cfg["name"],
            "limits": plan_cfg["limits"],
            "current": usage_map,
        },
        "recent_activity": [
            {
                "id": h.id,
                "action_type": h.action_type,
                "title": h.title,
                "created_at": h.created_at,
            }
            for h in history[:8]
        ],
        "recent_documents": [
            {
                "id": d.id,
                "title": d.doc_metadata.title if d.doc_metadata else d.original_filename,
                "original_filename": d.original_filename,
                "page_count": d.page_count,
                "status": d.status,
                "folder": d.folder,
                "created_at": d.created_at,
            }
            for d in docs[:5]
        ],
        "recent_saved_papers": [
            {
                "saved_id": sp.id,
                "title": sp.paper.title,
                "authors": sp.paper.authors_json or [],
                "year": sp.paper.publication_year,
                "source": sp.paper.source,
                "official_url": sp.paper.official_url,
            }
            for sp in saved_papers[:5]
        ],
        "recent_conversations": [
            {
                "id": c.id,
                "title": c.title,
                "mode": c.mode,
                "message_count": len(c.messages),
                "updated_at": c.updated_at,
            }
            for c in conversations[:5]
        ],
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "created_at": p.created_at,
            }
            for p in projects
        ],
        "charts": {
            "research_activity": [
                {"date": k, "count": activity_counts[k]} for k in sorted(activity_counts.keys())[-14:]
            ],
            "papers_by_year": [
                {"year": k, "count": year_counts[k]} for k in sorted(year_counts.keys())
            ],
            "research_topics": [
                {"topic": k, "count": v} for k, v in topic_counts.most_common(8)
            ],
            "document_status": [
                {"status": k, "count": v} for k, v in status_counts.items()
            ],
        },
    }
