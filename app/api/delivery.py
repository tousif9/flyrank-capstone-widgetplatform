"""Public, cacheable delivery endpoints: what the customer's page loads before anyone submits."""
import json

from fastapi import APIRouter, Request, Response

from app.db import get_pool
from app.errors import AppError
from app.repositories import widgets as widgets_repo
from app.services import delivery

router = APIRouter(tags=["public (widget)"])
JS = "application/javascript; charset=utf-8"


@router.api_route("/widget.js", methods=["GET", "HEAD"])  # HEAD: CDNs and link checkers use it
def loader():
    return Response(delivery.loader_js(), media_type=JS,
                    headers={"Cache-Control": f"public, max-age={delivery.LOADER_MAX_AGE}"})


@router.api_route("/static/widget.{version}.js", methods=["GET", "HEAD"])
def bundle(version: str):
    code, current = delivery.bundle()
    if version != current:
        raise AppError(404, "not_found", "Unknown bundle version.")
    return Response(code, media_type=JS,
                    headers={"Cache-Control": f"public, max-age={delivery.BUNDLE_MAX_AGE}, immutable"})


@router.api_route("/widgets/{widget_id}/config", methods=["GET", "HEAD"])
def config(widget_id: str, request: Request):
    with get_pool().connection() as conn:
        widget = widgets_repo.get_active_public(conn, widget_id)
    if widget is None:
        raise AppError(404, "not_found", "Widget not found or not active.", headers={"Cache-Control": "no-store"})
    body = json.dumps(delivery.public_config(widget), separators=(",", ":")).encode()
    etag = delivery.etag_for(body)
    headers = {"Cache-Control": f"public, max-age={delivery.CONFIG_MAX_AGE}", "ETag": etag}
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)  # "you already have it": no body sent
    return Response(body, media_type="application/json", headers=headers)
