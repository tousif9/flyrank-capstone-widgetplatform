"""Tenant authentication with API keys.

A key looks like wk_live_<random>. It is shown to the owner once; the database only stores its
SHA-256 hash, so a database leak does not leak working keys. Keys are never logged.
"""
import hashlib
import secrets

from fastapi import Header

from app.db import get_pool
from app.errors import AppError
from app.repositories import tenants as tenants_repo


def generate_api_key() -> str:
    return "wk_live_" + secrets.token_urlsafe(24)


def hash_api_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _unauthorized(message: str) -> AppError:
    return AppError(401, "unauthorized", message, headers={"WWW-Authenticate": "Bearer"})


def require_tenant(authorization: str | None = Header(default=None)) -> dict:
    """FastAPI dependency: the tenant that owns the Bearer key, or 401."""
    if not authorization:
        raise _unauthorized("Missing API key. Send: Authorization: Bearer <your key>.")
    scheme, _, key = authorization.partition(" ")
    if scheme.lower() != "bearer" or not key.strip():
        raise _unauthorized("Use the Bearer scheme: Authorization: Bearer <your key>.")
    with get_pool().connection() as conn:
        tenant = tenants_repo.get_by_key_hash(conn, hash_api_key(key.strip()))
    if tenant is None:
        raise _unauthorized("Invalid API key.")
    return tenant
