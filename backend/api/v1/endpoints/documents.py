import hashlib
from pathlib import Path
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import get_current_user, rate_limit
from backend.db.models import BackgroundJob, Document, ResearchProject, User
from backend.db.session import get_db
from backend.schemas.research import DocumentUpdateRequest, ProjectCreateRequest
from backend.services.pdf_service import PDFProcessingError, validate_pdf_bytes
from backend.services.queue_service import enqueue_job, process_document_record, serialize_job
from backend.services.rag_service import rag_service
from backend.services.storage_service import is_s3_uri, storage_service
from backend.services.usage_service import check_and_increment_usage

router = APIRouter()


def _serialize_document(doc: Document, include_text: bool = False) -> dict:
    meta = doc.doc_metadata
    payload = {
        "id": doc.id,
        "filename": doc.filename,
        "original_filename": doc.original_filename,
        "file_size_bytes": doc.file_size_bytes,
        "page_count": doc.page_count,
        "chunk_count": doc.chunk_count,
        "status": doc.status,
        "error_message": doc.error_message,
        "folder": doc.folder,
        "tags": doc.tags_json or [],
        "project_id": doc.project_id,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
        "title": meta.title if meta else doc.original_filename,
        "authors": meta.authors_json if meta else [],
        "abstract": meta.abstract if meta else None,
        "keywords": meta.keywords_json if meta else [],
        "year": meta.year if meta else None,
        "doi": meta.doi if meta else None,
        "sections_available": list((meta.sections_json or {}).keys()) if meta else [],
    }
    if include_text and meta:
        payload["sections"] = meta.sections_json or {}
        payload["pages"] = meta.pages_json or []
        payload["extracted_text"] = meta.extracted_text or ""
    return payload


@router.get("/projects")
def list_projects(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    projects = db.scalars(
        select(ResearchProject)
        .where(ResearchProject.user_id == user.id)
        .order_by(ResearchProject.created_at.desc())
    ).all()
    return {
        "projects": [
            {
                "id": p.id,
                "name": p.name,
                "description": p.description,
                "created_at": p.created_at,
            }
            for p in projects
        ]
    }


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(
    payload: ProjectCreateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    project = ResearchProject(
        user_id=user.id,
        name=payload.name.strip(),
        description=payload.description.strip() if payload.description else None,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return {
        "project": {
            "id": project.id,
            "name": project.name,
            "description": project.description,
            "created_at": project.created_at,
        }
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_documents(
    files: list[UploadFile] = File(...),
    folder: str = Form(default="General"),
    tags: str = Form(default=""),
    project_id: str | None = Form(default=None),
    _: None = Depends(rate_limit("document_upload", limit=30)),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    settings = get_settings()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    tag_list = [t.strip() for t in tags.split(",") if t.strip()]

    if project_id:
        project = db.scalar(
            select(ResearchProject).where(
                ResearchProject.id == project_id,
                ResearchProject.user_id == user.id,
            )
        )
        if not project:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Research project not found.")

    uploaded: list[dict] = []
    skipped_duplicates: list[dict] = []

    for upload in files:
        orig_name = Path(upload.filename or "document.pdf").name
        if not orig_name.lower().endswith(".pdf"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"'{orig_name}' is not a PDF file. Only .pdf uploads are permitted.",
            )

        data = await upload.read()
        if len(data) > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"'{orig_name}' exceeds the {settings.max_upload_size_mb} MB file limit.",
            )

        try:
            validate_pdf_bytes(data)
        except PDFProcessingError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc

        sha256_hash = hashlib.sha256(data).hexdigest()
        duplicate = db.scalar(
            select(Document).where(Document.user_id == user.id, Document.sha256_hash == sha256_hash)
        )
        if duplicate:
            skipped_duplicates.append(
                {
                    "original_filename": orig_name,
                    "existing_document_id": duplicate.id,
                    "title": duplicate.doc_metadata.title if duplicate.doc_metadata else duplicate.original_filename,
                }
            )
            continue

        check_and_increment_usage(db, user.id, "uploads", "uploads_per_month")

        safe_stem = re.sub(r"[^a-zA-Z0-9_.-]", "_", Path(orig_name).stem)[:80] or "paper"
        stored_filename = f"{uuid.uuid4().hex}_{safe_stem}.pdf"
        storage_location = storage_service.save_bytes(
            category="uploads",
            key=f"{user.id}/{stored_filename}",
            data=data,
            content_type="application/pdf",
        )

        doc = Document(
            user_id=user.id,
            project_id=project_id or None,
            filename=stored_filename,
            original_filename=orig_name,
            storage_path=storage_location,
            sha256_hash=sha256_hash,
            file_size_bytes=len(data),
            status="queued" if settings.async_upload_processing else "processing",
            folder=folder.strip() or "General",
            tags_json=tag_list,
        )
        db.add(doc)
        db.flush()

        if settings.async_upload_processing:
            job = enqueue_job(
                db,
                user_id=user.id,
                job_type="process_document",
                payload={"document_id": doc.id},
            )
            db.commit()
            db.refresh(doc)
            serialized = _serialize_document(doc)
            serialized["job_id"] = job.id
            uploaded.append(serialized)
            continue

        try:
            await process_document_record(db, doc)
            db.commit()
            db.refresh(doc)
            uploaded.append(_serialize_document(doc))
        except PDFProcessingError as exc:
            storage_service.delete(storage_location)
            db.rollback()
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc
        except Exception as exc:
            storage_service.delete(storage_location)
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to process uploaded PDF.",
            ) from exc

    return {
        "uploaded": uploaded,
        "skipped_duplicates": skipped_duplicates,
    }


@router.get("/jobs/{job_id}")
def get_job_status(
    job_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    job = db.scalar(
        select(BackgroundJob).where(
            BackgroundJob.id == job_id,
            BackgroundJob.user_id == user.id,
        )
    )
    if not job:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    return {"job": serialize_job(job)}


@router.get("")
def list_documents(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    docs = db.scalars(
        select(Document)
        .where(Document.user_id == user.id)
        .order_by(Document.created_at.desc())
    ).all()
    return {"documents": [_serialize_document(d) for d in docs]}


@router.get("/{document_id}")
def get_document(
    document_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return {"document": _serialize_document(doc, include_text=True)}


@router.get("/{document_id}/status")
def get_document_status(
    document_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return {
        "document_id": doc.id,
        "status": doc.status,
        "page_count": doc.page_count,
        "chunk_count": doc.chunk_count,
        "error_message": doc.error_message,
        "updated_at": doc.updated_at,
    }


@router.patch("/{document_id}")
def update_document(
    document_id: str,
    payload: DocumentUpdateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if payload.title is not None and doc.doc_metadata:
        doc.doc_metadata.title = payload.title.strip()
    if payload.folder is not None:
        doc.folder = payload.folder.strip() or "General"
    if payload.tags is not None:
        doc.tags_json = payload.tags
    if payload.project_id is not None:
        doc.project_id = payload.project_id or None

    db.commit()
    db.refresh(doc)
    return {"document": _serialize_document(doc)}


@router.get("/{document_id}/download")
def download_document(
    document_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    if is_s3_uri(doc.storage_path):
        if not storage_service.exists(doc.storage_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF file is missing.")
        data = storage_service.read_bytes(doc.storage_path)
        return Response(
            content=data,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{doc.original_filename}"'},
        )

    file_path = Path(doc.storage_path)
    if not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored PDF file is missing.")
    return FileResponse(
        path=file_path,
        filename=doc.original_filename,
        media_type="application/pdf",
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    doc = db.scalar(
        select(Document).where(Document.id == document_id, Document.user_id == user.id)
    )
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    rag_service.delete_document_vectors(user_id=user.id, document_id=doc.id)
    storage_service.delete(doc.storage_path)
    db.delete(doc)
    db.commit()
    return {"deleted": True, "document_id": document_id}
