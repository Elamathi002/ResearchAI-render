from functools import lru_cache
import json
import os
from pathlib import Path
from typing import Annotated, Any, List, Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_WEAK_SECRET_VALUES = {
    "",
    "change-me-in-production-researchai-jwt-secret-key",
    "replace_with_a_secure_random_secret_at_least_32_chars",
    "replace_with_64_char_random_secret",
    "your_jwt_secret_key",
    "secret",
}

_PLACEHOLDER_LLM_VALUES = {
    "",
    "your_llm_api_key",
    "your_llm_api_key_here",
    "your_llama_api_key",
    "your_llama_api_key_here",
    "replace_with_llama_api_key",
    "replace_with_llm_api_key",
}


class Settings(BaseSettings):
    app_name: str = "ResearchAI"
    app_env: str = "development"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    log_level: str = "INFO"

    cors_origins: Annotated[List[str], NoDecode] = Field(
        default=["http://localhost:5173", "http://127.0.0.1:5173"],
        validation_alias=AliasChoices("CORS_ORIGINS", "ALLOWED_ORIGINS"),
    )
    allowed_hosts: Annotated[List[str], NoDecode] = ["*"]
    frontend_public_url: str = "http://localhost:5173"
    require_https_cors_in_production: bool = True

    # Database (PostgreSQL in production, SQLite fallback for local dev/tests)
    database_url: str = "sqlite:///./storage/researchai.db"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800
    allow_sqlite_in_production: bool = False

    # Security & JWT
    jwt_secret_key: str = Field(
        default="change-me-in-production-researchai-jwt-secret-key",
        validation_alias=AliasChoices("JWT_SECRET_KEY", "JWT_SECRET"),
    )
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    refresh_token_remember_days: int = 30
    max_failed_login_attempts: int = 5
    lockout_minutes: int = 15
    rate_limit_requests_per_minute: int = 120

    # Modular LLM Provider (openai, llama, ollama, groq, together, openai_compatible)
    llm_provider: Literal["openai", "llama", "ollama", "groq", "together", "openai_compatible"] = "llama"
    llm_base_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_BASE_URL", "LLAMA_BASE_URL"),
    )
    llm_api_key: str | None = Field(
        default=None,
        validation_alias=AliasChoices("LLM_API_KEY", "LLAMA_API_KEY"),
    )
    llm_model: str = Field(
        default="llama3.1:8b",
        validation_alias=AliasChoices("LLM_MODEL", "LLAMA_MODEL"),
    )
    llm_embedding_model: str = Field(
        default="nomic-embed-text",
        validation_alias=AliasChoices("LLM_EMBEDDING_MODEL", "LLAMA_EMBEDDING_MODEL"),
    )
    llm_timeout_seconds: float = Field(
        default=90.0,
        validation_alias=AliasChoices("LLM_TIMEOUT_SECONDS", "LLAMA_TIMEOUT_SECONDS"),
    )
    llm_max_retries: int = 2

    # Backwards-compatible aliases exposed as read-only properties below
    # Storage & RAG
    storage_backend: Literal["local", "s3"] = "local"
    chroma_persist_directory: str = "./storage/chroma"
    upload_directory: str = "./storage/uploads"
    reports_directory: str = "./storage/reports"
    max_upload_size_mb: int = 25
    rag_top_k: int = 5
    rag_chunk_size: int = 1000
    rag_chunk_overlap: int = 180

    # S3 / MinIO Object Storage
    s3_endpoint_url: str | None = Field(
        default=None,
        validation_alias=AliasChoices("S3_ENDPOINT_URL", "S3_ENDPOINT"),
    )
    s3_bucket: str = "researchai-storage"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"
    s3_auto_create_bucket: bool = True

    # Redis (caching, distributed rate limiting & worker notifications)
    redis_url: str | None = None

    # Background Worker Queue
    async_upload_processing: bool = False
    queue_poll_interval_seconds: float = 2.0
    queue_max_attempts: int = 3

    # OCR (Tesseract fallback for scanned PDFs)
    ocr_enabled: bool = True
    ocr_language: str = "eng"
    ocr_dpi: int = 200

    # Scholarly Search Providers
    openalex_mailto: str | None = None
    semantic_scholar_api_key: str | None = None
    ncbi_api_key: str | None = None

    # Payments (Stripe - optional; disabled unless configured)
    stripe_secret_key: str | None = None
    stripe_webhook_secret: str | None = None
    stripe_webhook_tolerance_seconds: int = 300

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    @field_validator("cors_origins", "allowed_hosts", mode="before")
    @classmethod
    def _parse_list_env(cls, value: Any) -> list[str]:
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return []
            if raw.startswith("["):
                parsed = json.loads(raw)
                return [str(item).strip().rstrip("/") for item in parsed if str(item).strip()]
            return [item.strip().rstrip("/") for item in raw.split(",") if item.strip()]
        if isinstance(value, (list, tuple, set)):
            return [str(item).strip().rstrip("/") for item in value if str(item).strip()]
        return []

    @model_validator(mode="after")
    def _use_render_url(self):
        # Render sets RENDER_EXTERNAL_URL to the service's public https address
        url = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        if url:
            origins = [o for o in self.cors_origins if o.startswith("https://")]
            self.cors_origins = origins if url in origins else origins + [url]
            if not self.frontend_public_url.startswith("https://"):
                self.frontend_public_url = url
        return self

    @property
    def llama_base_url(self) -> str | None:
        return self.llm_base_url

    @property
    def llama_api_key(self) -> str | None:
        return self.llm_api_key

    @property
    def llama_model(self) -> str:
        return self.llm_model

    @property
    def llama_embedding_model(self) -> str:
        return self.llm_embedding_model

    @property
    def llama_timeout_seconds(self) -> float:
        return self.llm_timeout_seconds

    @property
    def upload_path(self) -> Path:
        path = Path(self.upload_directory)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def chroma_path(self) -> Path:
        path = Path(self.chroma_persist_directory)
        path.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def reports_path(self) -> Path:
        path = Path(self.reports_directory)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def validate_production_config(self) -> list[str]:
        """Validate critical security and infrastructure settings for production.

        Raises RuntimeError on fatal misconfiguration when app_env == 'production'.
        Returns a list of non-fatal warnings.
        """
        errors: list[str] = []
        warnings: list[str] = []

        secret = (self.jwt_secret_key or "").strip()
        if secret.lower() in _WEAK_SECRET_VALUES or len(secret) < 32:
            errors.append(
                "JWT_SECRET_KEY must be a unique cryptographically strong secret of at least 32 characters."
            )

        if not self.cors_origins:
            errors.append("CORS_ORIGINS must specify at least one allowed origin in production.")
        for origin in self.cors_origins:
            if origin == "*":
                errors.append("CORS_ORIGINS must not contain '*' when credentials are enabled.")
            elif self.require_https_cors_in_production and not origin.startswith("https://"):
                errors.append(f"CORS origin '{origin}' must use https:// in production.")

        if self.database_url.startswith("sqlite") and not self.allow_sqlite_in_production:
            errors.append(
                "SQLite is not supported for multi-instance production deployments. "
                "Configure PostgreSQL DATABASE_URL (or set ALLOW_SQLITE_IN_PRODUCTION=true for single-node evaluation)."
            )

        stripe_key = (self.stripe_secret_key or "").strip()
        stripe_wh = (self.stripe_webhook_secret or "").strip()
        if stripe_key and not stripe_wh:
            errors.append("STRIPE_WEBHOOK_SECRET must be set when STRIPE_SECRET_KEY is configured.")

        if self.storage_backend == "s3":
            if not (self.s3_bucket or "").strip():
                errors.append("S3_BUCKET must be set when STORAGE_BACKEND=s3.")
            if not (self.s3_access_key and self.s3_secret_key):
                warnings.append("S3 credentials not explicitly set; relying on IAM/environment credentials.")

        if self.llm_provider == "openai":
            if not (self.llm_api_key or "").strip() or (self.llm_api_key or "").strip().lower() in _PLACEHOLDER_LLM_VALUES:
                warnings.append("LLM_API_KEY is missing or a placeholder for OpenAI provider.")
        elif not (self.llm_base_url or "").strip():
            warnings.append("LLM_BASE_URL is not set; AI features will be unavailable.")
        elif (self.llm_api_key or "").strip() and (self.llm_api_key or "").strip().lower() in _PLACEHOLDER_LLM_VALUES:
            warnings.append("LLM_API_KEY appears to be a placeholder; authenticated providers will fail.")

        if not (self.redis_url or "").strip():
            warnings.append("REDIS_URL is not set; caching and rate limiting fall back to process-local memory.")

        if "*" in self.allowed_hosts:
            warnings.append("ALLOWED_HOSTS contains '*'; restrict to explicit production domain names.")

        if self.app_env == "production" and errors:
            raise RuntimeError(
                "Production configuration validation failed:\n- " + "\n- ".join(errors)
            )
        return warnings


@lru_cache
def get_settings() -> Settings:
    return Settings()
