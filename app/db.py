"""Database access: one connection pool per process, rows come back as dicts."""
from collections.abc import Iterator
from contextlib import contextmanager

from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.config import get_settings

_pool: ConnectionPool | None = None


def get_pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            get_settings().database_url,
            min_size=1,
            max_size=10,
            kwargs={"row_factory": dict_row, "options": "-c timezone=UTC"},  # timestamps come back in UTC
            open=True,
        )
    return _pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def transaction() -> Iterator:
    """Yields a connection inside one transaction: commit on success, roll back on any error."""
    with get_pool().connection() as conn:
        with conn.transaction():
            yield conn
