from fastapi import APIRouter

from backend.api.v1.endpoints import (
    assistant,
    auth,
    dashboard,
    documents,
    health,
    history,
    library,
    papers,
    reports,
    subscription,
    templates,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["Health"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(dashboard.router, prefix="/dashboard", tags=["Dashboard"])
api_router.include_router(papers.router, prefix="/papers", tags=["Papers"])
api_router.include_router(documents.router, prefix="/documents", tags=["Documents"])
api_router.include_router(assistant.router, prefix="/assistant", tags=["AI Assistant"])
api_router.include_router(reports.router, prefix="/reports", tags=["Reports"])
api_router.include_router(library.router, prefix="/library", tags=["Library"])
api_router.include_router(history.router, prefix="/history", tags=["History"])
api_router.include_router(templates.router, prefix="/templates", tags=["Templates"])
api_router.include_router(subscription.router, prefix="/subscription", tags=["Subscription"])
