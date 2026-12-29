import os
from pathlib import Path
import tempfile

import pytest

# Ensure test environment settings are isolated before importing app
_TMP_DIR = tempfile.TemporaryDirectory(prefix="researchai_test_", ignore_cleanup_errors=True)
_TMP_PATH = Path(_TMP_DIR.name)

os.environ["APP_ENV"] = "test"
os.environ["DATABASE_URL"] = f"sqlite:///{(_TMP_PATH / 'test_researchai.db').as_posix()}"
os.environ["UPLOAD_DIRECTORY"] = (_TMP_PATH / "uploads").as_posix()
os.environ["CHROMA_PERSIST_DIRECTORY"] = (_TMP_PATH / "chroma").as_posix()
os.environ["REPORTS_DIRECTORY"] = (_TMP_PATH / "reports").as_posix()
os.environ["JWT_SECRET_KEY"] = "test-only-secret-key-at-least-32-characters-long"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["REDIS_URL"] = ""
os.environ["ASYNC_UPLOAD_PROCESSING"] = "false"
os.environ["LLM_PROVIDER"] = "llama"
os.environ["LLM_BASE_URL"] = ""
os.environ["LLM_API_KEY"] = ""
os.environ["LLAMA_BASE_URL"] = ""
os.environ["LLAMA_API_KEY"] = ""

from fastapi.testclient import TestClient  # noqa: E402

from backend.core.config import get_settings  # noqa: E402
from backend.db.base import Base  # noqa: E402
from backend.db.session import SessionLocal, engine, init_db  # noqa: E402
from backend.main import app  # noqa: E402
from backend.services.rag_service import rag_service  # noqa: E402
from backend.services.template_seed import seed_default_templates  # noqa: E402


@pytest.fixture(autouse=True)
def clean_db():
    get_settings.cache_clear()
    Base.metadata.drop_all(bind=engine)
    init_db(engine)
    with SessionLocal() as db:
        seed_default_templates(db)
    rag_service.reset_client()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def client():
    with TestClient(app) as c:
        yield c


def register_and_login(
    client: TestClient,
    *,
    email: str = "ada@university.edu",
    full_name: str = "Ada Lovelace",
    password: str = "StrongPass123!",
) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
            "institution": "Oxford",
            "research_field": "Computer Science",
            "terms_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
