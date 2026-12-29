from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user
from backend.db.models import Document, SavedPaper, User
from backend.db.session import get_db

router = APIRouter()


@router.get("")
def get_library(
    q: str | None = Query(default=None),
    year: int | None = Query(default=None),
    author: str | None = Query(default=None),
    topic: str | None = Query(default=None),
    folder: str | None = Query(default=None),
    item_type: str = Query(default="all"),
    sort: str = Query(default="newest"),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    items: list[dict] = []

    if item_type in ("all", "uploaded"):
        docs = db.scalars(select(Document).where(Document.user_id == user.id)).all()
        for doc in docs:
            meta = doc.doc_metadata
            items.append(
                {
                    "id": doc.id,
                    "item_type": "uploaded_document",
                    "title": (meta.title if meta and meta.title else doc.original_filename),
                    "authors": (meta.authors_json if meta else []) or [],
                    "abstract": meta.abstract if meta else None,
                    "year": meta.year if meta else None,
                    "doi": meta.doi if meta else None,
                    "topics": (meta.keywords_json if meta else []) or [],
                    "folder": doc.folder,
                    "tags": doc.tags_json or [],
                    "page_count": doc.page_count,
                    "status": doc.status,
                    "original_filename": doc.original_filename,
                    "created_at": doc.created_at,
                }
            )

    if item_type in ("all", "saved"):
        saved = db.scalars(select(SavedPaper).where(SavedPaper.user_id == user.id)).all()
        for sp in saved:
            p = sp.paper
            items.append(
                {
                    "id": sp.id,
                    "paper_id": p.id,
                    "item_type": "saved_paper",
                    "source": p.source,
                    "title": p.title,
                    "authors": p.authors_json or [],
                    "abstract": p.abstract,
                    "year": p.publication_year,
                    "venue": p.venue,
                    "doi": p.doi,
                    "is_open_access": p.is_open_access,
                    "official_url": p.official_url,
                    "pdf_url": p.pdf_url,
                    "topics": p.topics_json or [],
                    "folder": sp.folder,
                    "tags": sp.tags_json or [],
                    "notes": sp.notes,
                    "created_at": sp.created_at,
                }
            )

    # Apply filters
    q_lower = q.lower().strip() if q else ""
    author_lower = author.lower().strip() if author else ""
    topic_lower = topic.lower().strip() if topic else ""

    filtered = []
    for item in items:
        if q_lower:
            haystack = " ".join(
                [
                    item.get("title") or "",
                    item.get("abstract") or "",
                    " ".join(item.get("authors") or []),
                    " ".join(item.get("tags") or []),
                ]
            ).lower()
            if q_lower not in haystack:
                continue
        if year is not None and item.get("year") != year:
            continue
        if folder and item.get("folder", "").lower() != folder.lower():
            continue
        if author_lower and not any(author_lower in a.lower() for a in item.get("authors") or []):
            continue
        if topic_lower and not any(topic_lower in t.lower() for t in item.get("topics") or []):
            continue
        filtered.append(item)

    if sort == "title":
        filtered.sort(key=lambda x: (x.get("title") or "").lower())
    elif sort == "year_desc":
        filtered.sort(key=lambda x: x.get("year") or 0, reverse=True)
    elif sort == "oldest":
        filtered.sort(key=lambda x: x["created_at"])
    else:
        filtered.sort(key=lambda x: x["created_at"], reverse=True)

    folders = sorted({item.get("folder") or "General" for item in items})
    return {
        "count": len(filtered),
        "folders": folders,
        "items": filtered,
    }
