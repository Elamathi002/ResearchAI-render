from contextlib import asynccontextmanager
import logging
from pathlib import Path
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.api.v1.router import api_router
from backend.core.config import get_settings
from backend.db.session import SessionLocal, init_db
from backend.services.template_seed import seed_default_templates

settings = get_settings()

logging.basicConfig(
    level=getattr(logging, (settings.log_level or "INFO").upper(), logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("researchai.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    current = get_settings()
    if current.app_env == "production":
        warnings = current.validate_production_config()
        for warning in warnings:
            logger.warning("Production config warning: %s", warning)
    app.state.settings = current
    current.upload_path
    current.chroma_path
    current.reports_path
    init_db()
    with SessionLocal() as db:
        seed_default_templates(db)
    logger.info(
        "ResearchAI API started (env=%s, provider=%s, model=%s)",
        current.app_env,
        current.llm_provider,
        current.llm_model,
    )
    yield


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="ResearchAI – Intelligent AI-Powered Academic Research Platform API",
    lifespan=lifespan,
    docs_url="/docs" if settings.app_env != "production" else None,
    redoc_url="/redoc" if settings.app_env != "production" else None,
)

if settings.allowed_hosts and "*" not in settings.allowed_hosts:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With", "Stripe-Signature", "X-Request-ID"],
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception("Unhandled error request_id=%s path=%s", request_id, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error.", "request_id": request_id},
    )


@app.middleware("http")
async def add_request_context_and_security_headers(request: Request, call_next):
    current_settings = get_settings()
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex[:16]
    request.state.request_id = request_id
    start = time.monotonic()

    response = await call_next(request)

    elapsed_ms = round((time.monotonic() - start) * 1000, 1)
    logger.info(
        "method=%s path=%s status=%d duration_ms=%s request_id=%s",
        request.method,
        request.url.path,
        response.status_code,
        elapsed_ms,
        request_id,
    )
    response.headers.setdefault("X-Request-ID", request_id)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; img-src 'self' data: https:; style-src 'self' 'unsafe-inline' https:; "
        "script-src 'self'; connect-src 'self' https:; font-src 'self' data: https:; frame-ancestors 'none';",
    )
    if current_settings.app_env == "production":
        response.headers.setdefault(
            "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
        )
    return response


app.include_router(api_router, prefix="/api/v1")

frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"

if frontend_dist.is_dir():
    assets_dir = frontend_dist / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/favicon.svg", include_in_schema=False)
    def serve_favicon() -> FileResponse:
        return FileResponse(frontend_dist / "favicon.svg")

    @app.get("/logo.png", include_in_schema=False)
    def serve_logo() -> FileResponse:
        return FileResponse(frontend_dist / "logo.png")

    @app.get("/icons.svg", include_in_schema=False)
    def serve_icons() -> FileResponse:
        return FileResponse(frontend_dist / "icons.svg")

    @app.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        return FileResponse(frontend_dist / "index.html")
