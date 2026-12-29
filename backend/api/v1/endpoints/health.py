from fastapi import APIRouter

router = APIRouter()


@router.get("")
def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "ResearchAI API"}


@router.get("/ready")
def readiness_check() -> dict:
    from sqlalchemy import text

    from backend.core.config import get_settings
    from backend.db.session import SessionLocal
    from backend.services.pdf_service import is_ocr_available
    from backend.services.redis_service import redis_health
    from backend.services.storage_service import storage_service

    settings = get_settings()
    checks: dict[str, dict] = {}
    overall_ok = True

    # Database check
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
        checks["database"] = {
            "ok": True,
            "dialect": "postgresql" if "postgres" in settings.database_url else "sqlite",
        }
    except Exception as exc:
        overall_ok = False
        settings = get_settings()
        checks["database"] = {
            "ok": False,
            "error": str(exc) if settings.app_env != "production" else "Database connection failed",
        }

    # Redis check (optional in dev)
    redis_status = redis_health()
    checks["redis"] = redis_status
    if redis_status.get("configured") and not redis_status.get("ok"):
        overall_ok = False

    # Storage backend check
    storage_status = storage_service.health()
    checks["storage"] = storage_status
    if not storage_status.get("ok"):
        overall_ok = False

    # OCR availability check (informational)
    checks["ocr"] = {
        "enabled": settings.ocr_enabled,
        "available": is_ocr_available(),
    }

    from backend.services.llama_service import llama_service

    checks["ai"] = llama_service.provider_metadata()

    checks["queue"] = {
        "async_upload_processing": settings.async_upload_processing,
        "mode": "redis+db" if redis_status.get("ok") else "db",
    }

    return {
        "status": "ready" if overall_ok else "degraded",
        "service": "ResearchAI API",
        "environment": settings.app_env,
        "checks": checks,
    }
