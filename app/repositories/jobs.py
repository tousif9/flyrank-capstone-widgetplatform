"""A small Postgres-backed job queue. SKIP LOCKED lets several workers share it without clashing."""
from psycopg.types.json import Jsonb


def enqueue(conn, kind: str, payload: dict, *, unique_key: str, max_attempts: int) -> None:
    conn.execute(
        """INSERT INTO jobs (kind, payload, unique_key, max_attempts) VALUES (%s, %s, %s, %s)
           ON CONFLICT (unique_key) DO NOTHING""",
        (kind, Jsonb(payload), unique_key, max_attempts),
    )


def claim_next(conn) -> dict | None:
    """Take the oldest due job. A job stuck in 'running' for 5 minutes (crashed worker) is taken again."""
    return conn.execute(
        """UPDATE jobs SET status = 'running', attempts = attempts + 1, updated_at = now()
           WHERE id = (
               SELECT id FROM jobs
               WHERE (status = 'queued' AND run_at <= now())
                  OR (status = 'running' AND updated_at < now() - interval '5 minutes')
               ORDER BY run_at FOR UPDATE SKIP LOCKED LIMIT 1)
           RETURNING id, kind, payload, attempts, max_attempts"""
    ).fetchone()


def mark_done(conn, job_id: int) -> None:
    conn.execute("UPDATE jobs SET status = 'done', last_error = NULL, updated_at = now() WHERE id = %s", (job_id,))


def schedule_retry(conn, job_id: int, delay_seconds: float, error: str) -> None:
    conn.execute(
        """UPDATE jobs SET status = 'queued', run_at = now() + make_interval(secs => %s),
                          last_error = %s, updated_at = now() WHERE id = %s""",
        (delay_seconds, error[:500], job_id),
    )


def mark_failed(conn, job_id: int, error: str) -> None:
    conn.execute(
        "UPDATE jobs SET status = 'failed', last_error = %s, updated_at = now() WHERE id = %s",
        (error[:500], job_id),
    )


def add_alert(conn, tenant_id, kind: str, message: str, ref: str) -> None:
    conn.execute(
        "INSERT INTO alerts (tenant_id, kind, message, ref) VALUES (%s, %s, %s, %s)",
        (tenant_id, kind, message[:500], ref),
    )
