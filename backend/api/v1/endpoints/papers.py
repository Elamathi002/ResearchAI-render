from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.security import get_current_user, get_optional_user, rate_limit
from backend.db.models import PaperMetadata, SavedPaper, User
from backend.db.session import get_db
from backend.schemas.research import PaperSaveRequest, SavedPaperUpdateRequest
from backend.services.scholar_service import scholar_service
from backend.services.usage_service import record_history

router = APIRouter()


def _serialize_saved(saved: SavedPaper) -> dict:
    p = saved.paper
    return {
        "saved_id": saved.id,
        "paper_id": p.id,
        "external_id": p.external_id,
        "source": p.source,
        "title": p.title,
        "authors": p.authors_json or [],
        "abstract": p.abstract,
        "publication_year": p.publication_year,
        "venue": p.venue,
        "doi": p.doi,
        "citation_count": p.citation_count,
        "is_open_access": p.is_open_access,
        "official_url": p.official_url,
        "pdf_url": p.pdf_url,
        "topics": p.topics_json or [],
        "folder": saved.folder,
        "tags": saved.tags_json or [],
        "notes": saved.notes,
        "project_id": saved.project_id,
        "created_at": saved.created_at,
    }


@router.get("/search")
async def search_papers(
    q: str = Query(..., min_length=2, max_length=300),
    source: str = Query(default="openalex"),
    limit: int = Query(default=10, ge=1, le=25),
    year: int | None = Query(default=None, ge=1900, le=2100),
    author: str | None = Query(default=None, max_length=150),
    doi: str | None = Query(default=None, max_length=200),
    venue: str | None = Query(default=None, max_length=200),
    domain: str | None = Query(default=None, max_length=150),
    _: None = Depends(rate_limit("paper_search", limit=40)),
    user: User | None = Depends(get_optional_user),
    db: Session = Depends(get_db),
) -> dict:
    result = await scholar_service.search(
        q,
        source=source,
        limit=limit,
        year=year,
        author=author,
        doi=doi,
        venue=venue,
        domain=domain,
    )

    if user is not None:
        record_history(
            db,
            user_id=user.id,
            action_type="paper_search",
            title=f"Paper search: {q}",
            query_or_target=q,
            result={
                "source": source,
                "count": len(result["papers"]),
                "providers_used": result["providers_used"],
            },
        )
        db.commit()

    return {
        "query": q,
        "count": len(result["papers"]),
        "providers_used": result["providers_used"],
        "warnings": result["errors"],
        "papers": result["papers"],
    }


@router.post("/save", status_code=status.HTTP_201_CREATED)
def save_paper(
    payload: PaperSaveRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = db.scalar(select(PaperMetadata).where(PaperMetadata.external_id == payload.external_id))
    if not paper:
        paper = PaperMetadata(
            external_id=payload.external_id,
            source=payload.source,
            title=payload.title[:600],
            authors_json=payload.authors,
            abstract=payload.abstract,
            publication_year=payload.publication_year,
            venue=payload.venue,
            doi=payload.doi,
            citation_count=payload.citation_count,
            is_open_access=payload.is_open_access,
            official_url=payload.official_url,
            pdf_url=payload.pdf_url,
            topics_json=payload.topics,
        )
        db.add(paper)
        db.flush()

    existing = db.scalar(
        select(SavedPaper).where(SavedPaper.user_id == user.id, SavedPaper.paper_id == paper.id)
    )
    if existing:
        existing.folder = payload.folder
        existing.tags_json = payload.tags
        if payload.notes is not None:
            existing.notes = payload.notes
        if payload.project_id is not None:
            existing.project_id = payload.project_id
        db.commit()
        db.refresh(existing)
        return {"saved": True, "paper": _serialize_saved(existing)}

    saved = SavedPaper(
        user_id=user.id,
        paper_id=paper.id,
        project_id=payload.project_id,
        folder=payload.folder,
        tags_json=payload.tags,
        notes=payload.notes,
    )
    db.add(saved)
    record_history(
        db,
        user_id=user.id,
        action_type="paper_saved",
        title=f"Saved paper: {paper.title[:160]}",
        query_or_target=paper.external_id,
    )
    db.commit()
    db.refresh(saved)
    return {"saved": True, "paper": _serialize_saved(saved)}


@router.get("/saved")
def list_saved_papers(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    rows = db.scalars(
        select(SavedPaper)
        .where(SavedPaper.user_id == user.id)
        .order_by(SavedPaper.created_at.desc())
    ).all()
    return {"papers": [_serialize_saved(row) for row in rows]}


@router.patch("/saved/{saved_id}")
def update_saved_paper(
    saved_id: str,
    payload: SavedPaperUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    saved = db.scalar(
        select(SavedPaper).where(SavedPaper.id == saved_id, SavedPaper.user_id == user.id)
    )
    if not saved:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved paper not found.")
    if payload.folder is not None:
        saved.folder = payload.folder
    if payload.tags is not None:
        saved.tags_json = payload.tags
    if payload.notes is not None:
        saved.notes = payload.notes
    db.commit()
    db.refresh(saved)
    return {"paper": _serialize_saved(saved)}


@router.delete("/saved/{saved_id}")
def delete_saved_paper(
    saved_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    saved = db.scalar(
        select(SavedPaper).where(SavedPaper.id == saved_id, SavedPaper.user_id == user.id)
    )
    if not saved:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved paper not found.")
    db.delete(saved)
    db.commit()
    return {"deleted": True}


@router.get("/{paper_id}")
def get_paper_details(
    paper_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    paper = db.get(PaperMetadata, paper_id)
    if not paper:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found.")
    saved = db.scalar(
        select(SavedPaper).where(SavedPaper.user_id == user.id, SavedPaper.paper_id == paper.id)
    )
    return {
        "id": paper.id,
        "external_id": paper.external_id,
        "source": paper.source,
        "title": paper.title,
        "authors": paper.authors_json or [],
        "abstract": paper.abstract,
        "publication_year": paper.publication_year,
        "venue": paper.venue,
        "doi": paper.doi,
        "citation_count": paper.citation_count,
        "is_open_access": paper.is_open_access,
        "official_url": paper.official_url,
        "pdf_url": paper.pdf_url,
        "topics": paper.topics_json or [],
        "is_saved": saved is not None,
    }
