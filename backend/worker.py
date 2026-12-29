"""Persistent distributed background worker process for ResearchAI.

Run one or more replicas with:
    python -m backend.worker

Works across multiple worker containers on PostgreSQL (FOR UPDATE SKIP LOCKED)
and uses Redis BRPOP wake-up signaling when REDIS_URL is configured.
"""

import logging
import os
import signal
import socket
import time

from backend.core.config import get_settings
from backend.db.session import SessionLocal, init_db
from backend.services.queue_service import claim_next_job, execute_job, recover_stale_jobs
from backend.services.redis_service import wait_for_job_signal

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("researchai.worker")

_running = True


def _handle_signal(signum, _frame) -> None:
    global _running
    logger.info("Received signal %s; shutting down worker gracefully.", signum)
    _running = False


def run_worker() -> None:
    settings = get_settings()
    if settings.app_env == "production":
        settings.validate_production_config()

    init_db()
    worker_id = f"{socket.gethostname()}:{os.getpid()}"
    logger.info("ResearchAI background worker started (worker_id=%s)", worker_id)

    signal.signal(signal.SIGTERM, _handle_signal)
    signal.signal(signal.SIGINT, _handle_signal)

    with SessionLocal() as db:
        recovered = recover_stale_jobs(db)
        if recovered:
            logger.warning("Recovered %d stale background job(s).", recovered)

    poll_interval = max(0.5, float(settings.queue_poll_interval_seconds))
    while _running:
        job = None
        try:
            with SessionLocal() as db:
                job = claim_next_job(db, worker_id=worker_id)
                if job:
                    logger.info("Claimed job %s (%s, attempt %d)", job.id, job.job_type, job.attempts)
                    result_job = execute_job(db, job)
                    logger.info("Job %s finished with status=%s", result_job.id, result_job.status)
        except Exception:
            logger.exception("Unexpected worker loop error.")
            time.sleep(poll_interval)
            continue

        if job is None:
            # Prefer immediate wake-up via Redis; otherwise sleep briefly before polling DB.
            signaled = wait_for_job_signal(timeout_seconds=poll_interval)
            if signaled is None:
                time.sleep(poll_interval)

    logger.info("ResearchAI background worker stopped cleanly (worker_id=%s)", worker_id)


if __name__ == "__main__":
    run_worker()
