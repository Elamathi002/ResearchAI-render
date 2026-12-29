import asyncio
from datetime import timedelta
import logging
from pathlib import Path
import tempfile
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import utcnow
from backend.db.models import BackgroundJob, Document, DocumentMetadata
from backend.services.pdf_service import (
    PDFProcessingError,
    chunk_pages,
    extract_pdf_content,
    is_ocr_available,
)
from backend.services.rag_service import rag_service
from backend.services.redis_service import publish_job_signal
from backend.services.storage_service import is_s3_uri, storage_service
from backend.services.usage_service import record_history

logger = logging.getLogger(__name__)


def serialize_job(job: BackgroundJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "job_type": job.job_type,
        "status": job.status,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error_message": job.error_message,
        "result": job.result_json or {},
        "worker_id": job.worker_id,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "completed_at": job.completed_at,
    }


def enqueue_job(
    db: Session,
    *,
    user_id: str | None,
    job_type: str,
    payload: dict[str, Any],
    max_attempts: int | None = None,
) -> BackgroundJob:
    settings = get_settings()
    job = BackgroundJob(
        user_id=user_id,
        job_type=job_type,
        status="queued",
        payload_json=payload,
        max_attempts=max_attempts or settings.queue_max_attempts,
        scheduled_at=utcnow(),
    )
    db.add(job)
    db.flush()
    publish_job_signal(job.id)
    return job


def claim_next_job(db: Session, *, worker_id: str) -> BackgroundJob | None:
    """Atomically claim the next due queued job across multiple workers."""
    now = utcnow()
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"

    stmt = (
        select(BackgroundJob)
        .where(BackgroundJob.status == "queued", BackgroundJob.scheduled_at <= now)
        .order_by(BackgroundJob.created_at.asc())
        .limit(1)
    )
    if dialect == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    candidate = db.scalar(stmt)
    if not candidate:
        return None

    updated = db.execute(
        update(BackgroundJob)
        .where(BackgroundJob.id == candidate.id, BackgroundJob.status == "queued")
        .values(
            status="running",
            worker_id=worker_id,
            attempts=BackgroundJob.attempts + 1,
            started_at=now,
            updated_at=now,
        )
    )
    if updated.rowcount == 0:
        db.rollback()
        return None

    db.commit()
    return db.get(BackgroundJob, candidate.id)


def recover_stale_jobs(db: Session, *, stale_after_minutes: int = 15) -> int:
    """Re-queue jobs stuck in 'running' state after a worker crash."""
    cutoff = utcnow() - timedelta(minutes=stale_after_minutes)
    stale_jobs = db.scalars(
        select(BackgroundJob).where(
            BackgroundJob.status == "running",
            BackgroundJob.started_at < cutoff,
        )
    ).all()
    count = 0
    for job in stale_jobs:
        if job.attempts >= job.max_attempts:
            job.status = "failed"
            job.error_message = "Job exceeded max attempts after worker interruption."
            job.completed_at = utcnow()
        else:
            job.status = "queued"
            job.worker_id = None
            job.scheduled_at = utcnow()
        count += 1
    if count:
        db.commit()
    return count


async def process_document_record(db: Session, doc: Document) -> dict[str, Any]:
    """Extract PDF content (with OCR fallback), store metadata, and index vectors in ChromaDB."""
    settings = get_settings()
    temp_path: Path | None = None
    try:
        if is_s3_uri(doc.storage_path):
            raw_bytes = storage_service.read_bytes(doc.storage_path)
            with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
                tmp.write(raw_bytes)
                temp_path = Path(tmp.name)
            target_path = temp_path
        else:
            target_path = Path(doc.storage_path)

        extracted = extract_pdf_content(target_path)
        doc.page_count = extracted["page_count"]
        doc.status = "scanned_warning" if extracted["is_scanned"] else "ready"
        if extracted["is_scanned"]:
            if not settings.ocr_enabled:
                doc.error_message = (
                    "Little or no selectable text was found. OCR is disabled (OCR_ENABLED=false)."
                )
            elif not is_ocr_available():
                doc.error_message = (
                    "Little or no selectable text was found. This appears to be a scanned PDF; "
                    "install Tesseract OCR to extract searchable text."
                )
            else:
                doc.error_message = (
                    "Little or no selectable text could be extracted even after OCR."
                )
        else:
            doc.error_message = None

        existing_meta = db.scalar(
            select(DocumentMetadata).where(DocumentMetadata.document_id == doc.id)
        )
        if existing_meta:
            existing_meta.title = extracted["title"]
            existing_meta.authors_json = extracted["authors"]
            existing_meta.abstract = extracted["abstract"]
            existing_meta.keywords_json = extracted["keywords"]
            existing_meta.sections_json = extracted["sections"]
            existing_meta.pages_json = extracted["pages"]
            existing_meta.extracted_text = extracted["extracted_text"]
            existing_meta.year = extracted["year"]
            existing_meta.doi = extracted["doi"]
        else:
            meta = DocumentMetadata(
                document_id=doc.id,
                title=extracted["title"],
                authors_json=extracted["authors"],
                abstract=extracted["abstract"],
                keywords_json=extracted["keywords"],
                sections_json=extracted["sections"],
                pages_json=extracted["pages"],
                extracted_text=extracted["extracted_text"],
                year=extracted["year"],
                doi=extracted["doi"],
            )
            db.add(meta)

        chunks = chunk_pages(
            extracted["pages"],
            chunk_size=settings.rag_chunk_size,
            overlap=settings.rag_chunk_overlap,
        )
        if chunks:
            indexed_count, _space = await rag_service.index_document_chunks(
                user_id=doc.user_id,
                document_id=doc.id,
                document_title=extracted["title"],
                chunks=chunks,
            )
            doc.chunk_count = indexed_count

        record_history(
            db,
            user_id=doc.user_id,
            action_type="document_upload",
            title=f"Uploaded PDF: {extracted['title'][:160]}",
            query_or_target=doc.original_filename,
            document_ids=[doc.id],
            result={
                "pages": doc.page_count,
                "chunks": doc.chunk_count,
                "status": doc.status,
                "ocr_applied": extracted.get("ocr_applied", False),
            },
        )
        return {
            "document_id": doc.id,
            "page_count": doc.page_count,
            "chunk_count": doc.chunk_count,
            "status": doc.status,
            "ocr_applied": extracted.get("ocr_applied", False),
        }
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)


async def execute_job_async(db: Session, job: BackgroundJob) -> BackgroundJob:
    """Execute a claimed BackgroundJob with retry/backoff semantics."""
    try:
        if job.job_type == "process_document":
            document_id = str((job.payload_json or {}).get("document_id") or "")
            doc = db.get(Document, document_id)
            if not doc:
                raise ValueError(f"Document '{document_id}' not found.")
            result = await process_document_record(db, doc)
        else:
            raise ValueError(f"Unsupported job_type: {job.job_type}")

        job.status = "completed"
        job.result_json = result
        job.error_message = None
        job.completed_at = utcnow()
        db.commit()
        return job
    except PDFProcessingError as exc:
        document_id = str((job.payload_json or {}).get("document_id") or "")
        doc = db.get(Document, document_id) if document_id else None
        if doc:
            doc.status = "failed"
            doc.error_message = exc.message
        job.status = "failed"
        job.error_message = exc.message
        job.completed_at = utcnow()
        db.commit()
        return job
    except Exception as exc:
        logger.exception("Background job %s (%s) failed on attempt %d", job.id, job.job_type, job.attempts)
        db.rollback()
        refreshed = db.get(BackgroundJob, job.id)
        if not refreshed:
            return job
        refreshed.error_message = str(exc)[:1000]
        if refreshed.attempts >= refreshed.max_attempts:
            refreshed.status = "failed"
            refreshed.completed_at = utcnow()
            if refreshed.job_type == "process_document":
                doc_id = str((refreshed.payload_json or {}).get("document_id") or "")
                doc = db.get(Document, doc_id) if doc_id else None
                if doc:
                    doc.status = "failed"
                    doc.error_message = "Document processing failed after retries."
        else:
            backoff_seconds = min(300, 2 ** refreshed.attempts * 5)
            refreshed.status = "queued"
            refreshed.worker_id = None
            refreshed.scheduled_at = utcnow() + timedelta(seconds=backoff_seconds)
        db.commit()
        return refreshed


def execute_job(db: Session, job: BackgroundJob) -> BackgroundJob:
    return asyncio.run(execute_job_async(db, job))
