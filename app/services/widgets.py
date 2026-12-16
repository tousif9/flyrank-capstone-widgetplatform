"""Widget rules: ids, defaults, the embed snippet. No SQL and no HTTP here."""
import secrets

from app.config import get_settings
from app.db import transaction
from app.errors import AppError
from app.repositories import widgets as repo
from app.schemas import WidgetCreate, WidgetUpdate

ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"  # no 0/o/1/l: easy to read aloud and copy


def new_widget_id() -> str:
    return "wgt_" + "".join(secrets.choice(ALPHABET) for _ in range(12))


def script_url(widget_id: str) -> str:
    return f"{get_settings().public_base_url.rstrip('/')}/widget.js?id={widget_id}"


def embed_snippet(widget_id: str) -> str:
    return f'<script src="{script_url(widget_id)}" async></script>'


def present(row: dict) -> dict:
    out = {k: v for k, v in row.items() if k != "tenant_id"}
    out["embed_snippet"] = embed_snippet(row["id"])
    return out


def _not_found(widget_id: str) -> AppError:
    # Same answer for "doesn't exist" and "belongs to someone else": ids of other tenants never leak.
    return AppError(404, "not_found", f"Widget {widget_id} not found.")


def create(tenant: dict, body: WidgetCreate) -> dict:
    data = body.model_dump()
    with transaction() as conn:
        row = repo.insert(conn, tenant["id"], new_widget_id(), data)
    return present(row)


def list_(tenant: dict, limit: int, offset: int) -> list[dict]:
    with transaction() as conn:
        return [present(r) for r in repo.list_for_tenant(conn, tenant["id"], limit, offset)]


def get(tenant: dict, widget_id: str) -> dict:
    with transaction() as conn:
        row = repo.get_for_tenant(conn, tenant["id"], widget_id)
    if row is None:
        raise _not_found(widget_id)
    return present(row)


def update(tenant: dict, widget_id: str, body: WidgetUpdate) -> dict:
    changes = body.model_dump(exclude_unset=True)
    for key in ("title", "button_text", "fields", "display", "allowed_origins", "is_active"):
        if key in changes and changes[key] is None:
            raise AppError(422, "validation_error", f"'{key}' cannot be null.")
    with transaction() as conn:
        row = repo.update_for_tenant(conn, tenant["id"], widget_id, changes)
    if row is None:
        raise _not_found(widget_id)
    return present(row)


def delete(tenant: dict, widget_id: str) -> None:
    with transaction() as conn:
        if not repo.delete_for_tenant(conn, tenant["id"], widget_id):
            raise _not_found(widget_id)


def embed(tenant: dict, widget_id: str) -> dict:
    get(tenant, widget_id)  # 404 unless it is this tenant's widget
    return {"widget_id": widget_id, "snippet": embed_snippet(widget_id), "script_url": script_url(widget_id)}
