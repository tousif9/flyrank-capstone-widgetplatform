"""Dev-only chaos switches for the acceptance probes: take geo provider A/B down, make email fail.

Enabled only when CHAOS_ENABLED=true, and guarded by the operator token (not a tenant key).
"""
import secrets

from fastapi import APIRouter, Depends, Header

from app.config import get_settings
from app.db import transaction
from app.errors import AppError
from app.repositories import chaos as repo
from app.schemas import ChaosUpdate

router = APIRouter(prefix="/api/dev", tags=["dev (chaos switches)"])


def require_operator(authorization: str | None = Header(default=None)) -> None:
    s = get_settings()
    if not s.chaos_enabled or not s.operator_token:
        raise AppError(404, "not_found", "Not Found")  # switched off: the route might as well not exist
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not secrets.compare_digest(token.strip(), s.operator_token):
        raise AppError(401, "unauthorized", "Operator token required.", headers={"WWW-Authenticate": "Bearer"})


@router.get("/chaos", dependencies=[Depends(require_operator)])
def get_chaos():
    with transaction() as conn:
        return repo.get_flags(conn)


@router.put("/chaos", dependencies=[Depends(require_operator)])
def set_chaos(body: ChaosUpdate):
    changes = body.model_dump(exclude_none=True)
    with transaction() as conn:
        return repo.set_flags(conn, changes)
