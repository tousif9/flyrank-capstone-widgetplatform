"""Public endpoints for the widget: submissions. No auth; the whole internet is the client."""
import json

from fastapi import APIRouter, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.config import get_settings
from app.errors import AppError, _readable
from app.schemas import SubmissionAccepted, SubmissionIn
from app.services import submissions as service

router = APIRouter(tags=["public (widget)"])


def client_ip(request: Request) -> str | None:
    if get_settings().trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


async def read_limited_body(request: Request, limit: int) -> bytes:
    """Reject oversized bodies without buffering them: check Content-Length, then count while streaming."""
    too_big = AppError(413, "payload_too_large", f"The request body is larger than {limit // 1024} KB.")
    length = request.headers.get("content-length")
    if length and length.isdigit() and int(length) > limit:
        raise too_big
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > limit:
            raise too_big
    return bytes(body)


@router.post("/submissions", status_code=201, response_model=SubmissionAccepted,
             responses={200: {"description": "Idempotent replay: already stored, nothing new"}})
async def create_submission(request: Request, idempotency_key: str | None = Header(default=None)):
    raw = await read_limited_body(request, get_settings().max_body_bytes)
    if "application/json" not in request.headers.get("content-type", ""):
        raise AppError(415, "unsupported_media_type", "Send the body as application/json.")
    try:
        payload = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise AppError(400, "invalid_json", "The request body is not valid JSON.")
    try:
        body = SubmissionIn.model_validate(payload)
    except ValidationError as exc:
        raise AppError(422, "validation_error", "The request body is invalid.", details=_readable(exc.errors()))

    result = await run_in_threadpool(
        service.submit, body, ip=client_ip(request), origin=request.headers.get("origin"),
        idempotency_key=idempotency_key,
    )
    return JSONResponse(result, status_code=200 if result["replayed"] else 201)
