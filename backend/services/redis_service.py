import logging
import threading
import time
from typing import Any

from backend.core.config import get_settings

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_redis_client: Any = None
_redis_url_cached: str | None = None
_warned_unavailable = False

QUEUE_CHANNEL = "researchai:jobs:ready"


def get_redis_client() -> Any | None:
    """Return a connected Redis client if REDIS_URL is configured and reachable, else None."""
    global _redis_client, _redis_url_cached, _warned_unavailable

    settings = get_settings()
    url = (settings.redis_url or "").strip()
    if not url:
        return None

    with _lock:
        if _redis_client is not None and _redis_url_cached == url:
            return _redis_client
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(
                url,
                decode_responses=True,
                socket_connect_timeout=2,
                socket_timeout=2,
                health_check_interval=30,
            )
            client.ping()
            _redis_client = client
            _redis_url_cached = url
            _warned_unavailable = False
            return _redis_client
        except Exception as exc:
            if not _warned_unavailable:
                logger.warning("Redis unavailable at %s (%s); falling back to local mode.", url, exc)
                _warned_unavailable = True
            _redis_client = None
            _redis_url_cached = None
            return None


def reset_redis_client() -> None:
    global _redis_client, _redis_url_cached, _warned_unavailable
    with _lock:
        _redis_client = None
        _redis_url_cached = None
        _warned_unavailable = False


def redis_health() -> dict[str, Any]:
    settings = get_settings()
    url = (settings.redis_url or "").strip()
    if not url:
        return {"configured": False, "ok": False, "mode": "in-memory-fallback"}
    client = get_redis_client()
    if client is None:
        return {"configured": True, "ok": False, "mode": "unavailable"}
    try:
        start = time.monotonic()
        client.ping()
        latency_ms = round((time.monotonic() - start) * 1000, 2)
        return {"configured": True, "ok": True, "latency_ms": latency_ms, "mode": "redis"}
    except Exception as exc:
        reset_redis_client()
        return {"configured": True, "ok": False, "error": str(exc), "mode": "unavailable"}


def check_redis_rate_limit(key: str, limit: int, window_seconds: int = 60) -> bool | None:
    """Fixed-window distributed rate limit via Redis.

    Returns True if allowed, False if limit exceeded, or None if Redis is unavailable.
    """
    client = get_redis_client()
    if client is None:
        return None
    bucket = int(time.time()) // max(window_seconds, 1)
    redis_key = f"researchai:rl:{key}:{bucket}"
    try:
        pipe = client.pipeline(transaction=True)
        pipe.incr(redis_key)
        pipe.expire(redis_key, window_seconds + 5)
        count, _ = pipe.execute()
        return int(count) <= limit
    except Exception as exc:
        logger.warning("Redis rate-limit check failed (%s); falling back to memory.", exc)
        return None


def publish_job_signal(job_id: str) -> None:
    """Best-effort wake-up signal so idle workers claim queued DB jobs immediately."""
    client = get_redis_client()
    if client is None:
        return
    try:
        client.lpush(QUEUE_CHANNEL, job_id)
        client.ltrim(QUEUE_CHANNEL, 0, 9999)
    except Exception:
        pass


def wait_for_job_signal(timeout_seconds: float = 2.0) -> str | None:
    """Block briefly on Redis queue channel; returns None if Redis is unused or timed out."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        result = client.brpop(QUEUE_CHANNEL, timeout=max(1, int(timeout_seconds)))
        if result:
            return str(result[1])
        return None
    except Exception:
        return None


def cache_get(key: str) -> str | None:
    """Read a string value from Redis cache, returning None if missing or unavailable."""
    client = get_redis_client()
    if client is None:
        return None
    try:
        return client.get(f"researchai:cache:{key}")
    except Exception:
        return None


def cache_set(key: str, value: str, ttl_seconds: int = 300) -> bool:
    """Write a string value to Redis cache with TTL; gracefully no-ops when unavailable."""
    client = get_redis_client()
    if client is None:
        return False
    try:
        client.setex(f"researchai:cache:{key}", max(1, ttl_seconds), value)
        return True
    except Exception:
        return False


def cache_delete(key: str) -> None:
    client = get_redis_client()
    if client is None:
        return
    try:
        client.delete(f"researchai:cache:{key}")
    except Exception:
        pass
