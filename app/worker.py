"""Background worker: runs queued jobs off the request path, with retries, backoff and a failure alert.

Run: python -m app.worker
"""
import logging
import signal
import time

from app.config import get_settings
from app.db import close_pool, transaction
from app.migrate import migrate
from app.repositories import jobs as repo
from app.repositories import submissions as submissions_repo
from app.services import notifications

log = logging.getLogger("worker")

HANDLERS = {"notify_owner": notifications.notify_owner}


def backoff(attempt: int) -> float:
    return get_settings().job_backoff_seconds * 2 ** (attempt - 1)  # 2 s, 4 s, 8 s ...


def run_one() -> bool:
    """Claim and run one due job. Returns False when nothing was due."""
    with transaction() as conn:
        job = repo.claim_next(conn)
    if job is None:
        return False
    try:
        HANDLERS[job["kind"]](job["payload"])
    except Exception as exc:
        error = f"{type(exc).__name__}: {exc}"
        with transaction() as conn:
            if job["attempts"] >= job["max_attempts"]:
                repo.mark_failed(conn, job["id"], error)
                tenant_id = None
                if "submission_id" in job["payload"]:
                    sub = submissions_repo.get_for_notification(conn, job["payload"]["submission_id"])
                    tenant_id = sub["tenant_id"] if sub else None
                message = f"Job {job['kind']} #{job['id']} failed after {job['attempts']} attempts: {error}"
                repo.add_alert(conn, tenant_id, "job_failed", message, f"job:{job['id']}")
                log.error("ALERT %s", message)  # the failure alert: a log line ops can page on + a row the owner sees
            else:
                delay = backoff(job["attempts"])
                repo.schedule_retry(conn, job["id"], delay, error)
                log.warning("job %s #%s attempt %s/%s failed (%s), retry in %.0f s",
                            job["kind"], job["id"], job["attempts"], job["max_attempts"], error, delay)
        return True
    with transaction() as conn:
        repo.mark_done(conn, job["id"])
    log.info("job %s #%s done (attempt %s)", job["kind"], job["id"], job["attempts"])
    return True


def run_due() -> int:
    """Run every job that is due right now (used by tests and the probe script)."""
    count = 0
    while run_one():
        count += 1
    return count


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    migrate()
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker started, polling every %.1f s", get_settings().worker_poll_seconds)
    try:
        while not stopping:
            if not run_one():
                time.sleep(get_settings().worker_poll_seconds)
    finally:
        close_pool()
        log.info("worker stopped")


if __name__ == "__main__":
    main()
