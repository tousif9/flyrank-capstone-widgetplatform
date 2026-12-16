"""Applies migrations/*.sql in name order, each once, each in its own transaction.

Run: python -m app.migrate   (the API also runs it on startup). An advisory lock stops the
API and the worker from migrating at the same time.
"""
import logging
from pathlib import Path

from app.db import close_pool, get_pool

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
LOCK_ID = 7_202_612  # any constant shared by every process

log = logging.getLogger("migrate")


def migrate() -> list[str]:
    applied: list[str] = []
    with get_pool().connection() as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (LOCK_ID,))
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                " version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
            )
            conn.commit()
            done = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.name in done:
                    continue
                with conn.transaction():
                    conn.execute(path.read_text())
                    conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.name,))
                applied.append(path.name)
                log.info("applied migration %s", path.name)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (LOCK_ID,))
            conn.commit()
    return applied


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    try:
        print("applied:", migrate() or "nothing new")
    finally:
        close_pool()
