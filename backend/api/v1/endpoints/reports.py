from pathlib import Path
import tempfile
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.security import get_current_user, utcnow
from backend.db.models import Document, GeneratedReport, User
from backend.db.session import get_db
from backend.schemas.research import ReportGenerateRequest
from backend.services.llama_service import LlamaError, llama_service
from backend.services.report_service import (
    export_report_docx,
    export_report_pdf,
    export_table_csv,
    export_table_xlsx,
)
from backend.services.storage_service import is_s3_uri, storage_service
from backend.services.usage_service import check_and_increment_usage, record_history

router = APIRouter()


@router.post("/generate", status_code=status.HTTP_201_CREATED)
async def generate_report(
    payload: ReportGenerateRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    check_and_increment_usage(db, user.id, "reports", "reports_per_month")
    settings = get_settings()

    docs = []
    if payload.document_ids:
        docs = list(
            db.scalars(
                select(Document).where(
                    Document.user_id == user.id,
                    Document.id.in_(payload.document_ids),
                )
            ).all()
        )
        if len(docs) != len(set(payload.document_ids)):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="One or more selected documents were not found.",
            )

    sections: list[dict] = []
    references: list[str] = []
    table_rows: list[dict] = []

    for doc in docs:
        meta = doc.doc_metadata
        title = meta.title if meta and meta.title else doc.original_filename
        authors = ", ".join(meta.authors_json or []) if meta else "Unknown"
        year = meta.year if meta else None
        doi = meta.doi if meta else None
        abstract = (meta.abstract or "")[:800] if meta else ""
        references.append(
            f"{title} — {authors or 'Author N/A'} ({year or 'Year N/A'})"
            + (f" DOI: {doi}" if doi else "")
        )
        table_rows.append(
            {
                "document_id": doc.id,
                "title": title,
                "authors": authors,
                "year": year or "",
                "doi": doi or "",
                "pages": doc.page_count,
                "abstract_excerpt": abstract[:300],
            }
        )

    if "selected_papers" in payload.include_sections:
        sections.append(
            {
                "heading": "Selected Papers (Verified Document Metadata)",
                "content": references or ["No uploaded PDF documents were attached to this report."],
            }
        )

    if "summaries" in payload.include_sections and docs:
        summary_lines = []
        for doc in docs:
            meta = doc.doc_metadata
            title = meta.title if meta and meta.title else doc.original_filename
            excerpt = (meta.abstract or (meta.extracted_text or "")[:600]) if meta else ""
            summary_lines.append(f"{title}: {excerpt or 'No text extracted.'}")
        sections.append(
            {"heading": "Document Evidence & Abstracts", "content": summary_lines}
        )

    if llama_service.is_configured() and docs:
        doc_context = "\n\n".join(
            f"Document: {(d.doc_metadata.title if d.doc_metadata else d.original_filename)}\n"
            f"{((d.doc_metadata.extracted_text or '')[:4500]) if d.doc_metadata else ''}"
            for d in docs
        )
        try:
            ai_sections = await llama_service.generate_json(
                f"Research Topic: {payload.topic}\n\nDocuments:\n{doc_context}\n\n"
                "Generate structured JSON with keys: key_findings (list of strings grounded in the documents), "
                "research_gaps (list of strings noting limitations or gaps), "
                "future_suggestions (list of strings clearly labeled as AI hypotheses for further study).",
                system_instruction="Synthesize academic report sections strictly grounded in the provided documents.",
            )
            if "findings" in payload.include_sections:
                sections.append(
                    {
                        "heading": "Key Findings (Grounded in Documents)",
                        "content": ai_sections.get("key_findings") or ["No specific findings synthesized."],
                    }
                )
            if "research_gaps" in payload.include_sections:
                sections.append(
                    {
                        "heading": "Identified Research Gaps",
                        "content": ai_sections.get("research_gaps") or ["No explicit gaps identified."],
                    }
                )
            if "future_suggestions" in payload.include_sections:
                sections.append(
                    {
                        "heading": "AI-Generated Future Research Suggestions (Hypotheses)",
                        "content": ai_sections.get("future_suggestions") or [],
                    }
                )
        except LlamaError:
            sections.append(
                {
                    "heading": "AI Synthesis Notice",
                    "content": "AI synthesis could not be completed during report generation; verified document metadata is included above.",
                }
            )
    else:
        sections.append(
            {
                "heading": "Synthesis Scope Note",
                "content": (
                    "Report compiled from verified document metadata and extracted sections. "
                    + ("Configure LLAMA_BASE_URL to enable AI-assisted findings and gap synthesis." if not llama_service.is_configured() else "")
                ).strip(),
            }
        )

    if "references" in payload.include_sections:
        sections.append(
            {
                "heading": "References",
                "content": references or ["No document references attached."],
            }
        )

    generated_at = utcnow().strftime("%Y-%m-%d %H:%M UTC")
    report_payload = {
        "title": payload.title.strip(),
        "topic": payload.topic.strip(),
        "generated_at": generated_at,
        "sections": sections,
        "rows": table_rows,
    }

    report_id = str(uuid.uuid4())
    media_types = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }

    if settings.storage_backend == "s3":
        with tempfile.NamedTemporaryFile(suffix=f".{payload.format}", delete=False) as tmp:
            temp_path = Path(tmp.name)
        try:
            if payload.format == "pdf":
                export_report_pdf(temp_path, report_payload)
            elif payload.format == "docx":
                export_report_docx(temp_path, report_payload)
            elif payload.format == "csv":
                export_table_csv(temp_path, table_rows)
            elif payload.format == "xlsx":
                export_table_xlsx(temp_path, table_rows)
            stored_location = storage_service.save_file(
                category="reports",
                key=f"{user.id}/{report_id}.{payload.format}",
                local_source=temp_path,
                content_type=media_types.get(payload.format, "application/octet-stream"),
            )
        finally:
            temp_path.unlink(missing_ok=True)
    else:
        user_reports_dir = settings.reports_path / user.id
        file_path = user_reports_dir / f"{report_id}.{payload.format}"
        if payload.format == "pdf":
            export_report_pdf(file_path, report_payload)
        elif payload.format == "docx":
            export_report_docx(file_path, report_payload)
        elif payload.format == "csv":
            export_table_csv(file_path, table_rows)
        elif payload.format == "xlsx":
            export_table_xlsx(file_path, table_rows)
        stored_location = str(file_path)

    record = GeneratedReport(
        id=report_id,
        user_id=user.id,
        title=payload.title.strip(),
        topic=payload.topic.strip(),
        format=payload.format,
        file_path=stored_location,
        document_ids_json=[d.id for d in docs],
        content_json=report_payload,
    )
    db.add(record)
    record_history(
        db,
        user_id=user.id,
        action_type="report_generated",
        title=f"Report ({payload.format.upper()}): {payload.title.strip()[:150]}",
        document_ids=[d.id for d in docs],
    )
    db.commit()
    db.refresh(record)

    return {
        "report": {
            "id": record.id,
            "title": record.title,
            "topic": record.topic,
            "format": record.format,
            "document_ids": record.document_ids_json,
            "content": record.content_json,
            "created_at": record.created_at,
        }
    }


@router.get("")
def list_reports(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    reports = db.scalars(
        select(GeneratedReport)
        .where(GeneratedReport.user_id == user.id)
        .order_by(GeneratedReport.created_at.desc())
    ).all()
    return {
        "reports": [
            {
                "id": r.id,
                "title": r.title,
                "topic": r.topic,
                "format": r.format,
                "document_ids": r.document_ids_json or [],
                "content": r.content_json,
                "created_at": r.created_at,
            }
            for r in reports
        ]
    }


@router.get("/{report_id}/download")
def download_report(
    report_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.scalar(
        select(GeneratedReport).where(
            GeneratedReport.id == report_id,
            GeneratedReport.user_id == user.id,
        )
    )
    if not report or not report.file_path:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")

    media_types = {
        "pdf": "application/pdf",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "csv": "text/csv",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }
    safe_filename = f"{report.title[:60].replace(' ', '_')}.{report.format}"
    content_type = media_types.get(report.format, "application/octet-stream")

    if is_s3_uri(report.file_path):
        if not storage_service.exists(report.file_path):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report file is missing.")
        return Response(
            content=storage_service.read_bytes(report.file_path),
            media_type=content_type,
            headers={"Content-Disposition": f'attachment; filename="{safe_filename}"'},
        )

    path = Path(report.file_path)
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Generated report file is missing.")

    return FileResponse(
        path=path,
        filename=safe_filename,
        media_type=content_type,
    )


@router.delete("/{report_id}")
def delete_report(
    report_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    report = db.scalar(
        select(GeneratedReport).where(
            GeneratedReport.id == report_id,
            GeneratedReport.user_id == user.id,
        )
    )
    if not report:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
    storage_service.delete(report.file_path)
    db.delete(report)
    db.commit()
    return {"deleted": True}
