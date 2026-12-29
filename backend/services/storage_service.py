import logging
from pathlib import Path
import threading
from typing import Any

from backend.core.config import get_settings

logger = logging.getLogger(__name__)

_S3_PREFIX = "s3://"


def is_s3_uri(path_or_uri: str | None) -> bool:
    return bool(path_or_uri and path_or_uri.startswith(_S3_PREFIX))


def parse_s3_uri(uri: str) -> tuple[str, str]:
    without = uri[len(_S3_PREFIX) :]
    bucket, _, key = without.partition("/")
    if not bucket or not key:
        raise ValueError(f"Invalid S3 URI: {uri}")
    return bucket, key


class StorageService:
    """Unified file storage supporting local filesystem and S3-compatible object storage (MinIO/AWS S3/R2)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._s3_client: Any = None
        self._ensured_buckets: set[str] = set()

    def reset_client(self) -> None:
        with self._lock:
            self._s3_client = None
            self._ensured_buckets.clear()

    def _get_s3_client(self):
        settings = get_settings()
        with self._lock:
            if self._s3_client is not None:
                return self._s3_client
            import boto3  # type: ignore[import-not-found]
            from botocore.config import Config  # type: ignore[import-not-found]

            kwargs: dict[str, Any] = {
                "service_name": "s3",
                "region_name": settings.s3_region or "us-east-1",
                "config": Config(signature_version="s3v4", retries={"max_attempts": 3}),
            }
            if settings.s3_endpoint_url:
                kwargs["endpoint_url"] = settings.s3_endpoint_url
            if settings.s3_access_key and settings.s3_secret_key:
                kwargs["aws_access_key_id"] = settings.s3_access_key
                kwargs["aws_secret_access_key"] = settings.s3_secret_key

            self._s3_client = boto3.client(**kwargs)
            return self._s3_client

    def _ensure_bucket(self, client: Any, bucket: str) -> None:
        settings = get_settings()
        if bucket in self._ensured_buckets or not settings.s3_auto_create_bucket:
            return
        try:
            client.head_bucket(Bucket=bucket)
            self._ensured_buckets.add(bucket)
        except Exception:
            try:
                client.create_bucket(Bucket=bucket)
                self._ensured_buckets.add(bucket)
            except Exception as exc:
                logger.warning("Unable to auto-create S3 bucket '%s': %s", bucket, exc)

    def _safe_local_path(self, base_dir: Path, relative_key: str) -> Path:
        base_resolved = base_dir.resolve()
        target = (base_resolved / relative_key).resolve()
        if not target.is_relative_to(base_resolved):
            raise ValueError("Invalid storage key: path traversal blocked.")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def save_bytes(
        self,
        *,
        category: str,
        key: str,
        data: bytes,
        content_type: str = "application/octet-stream",
    ) -> str:
        """Persist bytes in configured backend and return local path or s3:// URI."""
        settings = get_settings()
        clean_key = key.lstrip("/").replace("\\", "/")

        if settings.storage_backend == "s3":
            client = self._get_s3_client()
            bucket = settings.s3_bucket
            self._ensure_bucket(client, bucket)
            object_key = f"{category}/{clean_key}"
            client.put_object(
                Bucket=bucket,
                Key=object_key,
                Body=data,
                ContentType=content_type,
            )
            return f"{_S3_PREFIX}{bucket}/{object_key}"

        base = settings.upload_path if category == "uploads" else settings.reports_path
        target = self._safe_local_path(base, clean_key)
        target.write_bytes(data)
        return str(target)

    def save_file(
        self,
        *,
        category: str,
        key: str,
        local_source: Path,
        content_type: str = "application/octet-stream",
    ) -> str:
        return self.save_bytes(
            category=category,
            key=key,
            data=local_source.read_bytes(),
            content_type=content_type,
        )

    def read_bytes(self, path_or_uri: str) -> bytes:
        if is_s3_uri(path_or_uri):
            bucket, key = parse_s3_uri(path_or_uri)
            client = self._get_s3_client()
            resp = client.get_object(Bucket=bucket, Key=key)
            return resp["Body"].read()
        return Path(path_or_uri).read_bytes()

    def exists(self, path_or_uri: str | None) -> bool:
        if not path_or_uri:
            return False
        if is_s3_uri(path_or_uri):
            try:
                bucket, key = parse_s3_uri(path_or_uri)
                self._get_s3_client().head_object(Bucket=bucket, Key=key)
                return True
            except Exception:
                return False
        return Path(path_or_uri).is_file()

    def delete(self, path_or_uri: str | None) -> None:
        if not path_or_uri:
            return
        if is_s3_uri(path_or_uri):
            try:
                bucket, key = parse_s3_uri(path_or_uri)
                self._get_s3_client().delete_object(Bucket=bucket, Key=key)
            except Exception as exc:
                logger.warning("Failed to delete S3 object %s: %s", path_or_uri, exc)
            return
        Path(path_or_uri).unlink(missing_ok=True)

    def health(self) -> dict[str, Any]:
        settings = get_settings()
        if settings.storage_backend == "s3":
            try:
                client = self._get_s3_client()
                self._ensure_bucket(client, settings.s3_bucket)
                client.head_bucket(Bucket=settings.s3_bucket)
                return {
                    "ok": True,
                    "backend": "s3",
                    "bucket": settings.s3_bucket,
                    "endpoint": settings.s3_endpoint_url or "aws-default",
                }
            except Exception as exc:
                return {
                    "ok": False,
                    "backend": "s3",
                    "bucket": settings.s3_bucket,
                    "error": str(exc),
                }
        try:
            settings.upload_path
            settings.reports_path
            return {"ok": True, "backend": "local"}
        except Exception as exc:
            return {"ok": False, "backend": "local", "error": str(exc)}


storage_service = StorageService()
