"""Reads the chaos switches. When CHAOS_ENABLED is false they are always off, whatever the table says."""
from app.config import get_settings
from app.db import get_pool
from app.repositories import chaos as repo


def flags() -> dict[str, bool]:
    if not get_settings().chaos_enabled:
        return {name: False for name in repo.FLAGS}
    with get_pool().connection() as conn:
        return repo.get_flags(conn)
