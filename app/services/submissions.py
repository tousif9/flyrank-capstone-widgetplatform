"""The public submission pipeline. Cheap checks first, the database last, side effects never inline.

envelope (done by the HTTP layer) -> rate limit (IP + widget) -> widget exists -> rate limit (widget)
-> origin allowed -> spam -> fields valid -> idempotency replay -> geo chain
-> ONE transaction: store the submission + queue the notification job
"""
import logging
import math
import re
import uuid

from psycopg.errors import UniqueViolation

from app.config import get_settings
from app.db import get_pool, transaction
from app.errors import AppError
from app.repositories import jobs as jobs_repo
from app.repositories import submissions as repo
from app.repositories import widgets as widgets_repo
from app.schemas import SubmissionIn
from app.services import chaos, geo
from app.services.field_validation import clean_fields
from app.services.ratelimit import limiter
from app.services.spam import spam_reason

log = logging.getLogger("submissions")
IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9_\-]{8,100}$")
NOTIFY_JOB = "notify_owner"


def _too_many(retry_after: float) -> AppError:
    seconds = max(1, math.ceil(retry_after))
    return AppError(429, "rate_limited", f"Too many submissions. Try again in {seconds} s.",
                    headers={"Retry-After": str(seconds)})


def submit(body: SubmissionIn, *, ip: str | None, origin: str | None, idempotency_key: str | None) -> dict:
    s = get_settings()
    if idempotency_key is not None and not IDEMPOTENCY_KEY.match(idempotency_key):
        raise AppError(422, "validation_error", "Idempotency-Key must be 8-100 letters, digits, '-' or '_'.")

    # 1. Per visitor per widget: one IP can't flood one form. Checked before touching the database.
    wait = limiter.hit(f"ipw:{ip}:{body.widget_id}", s.rate_ip_widget_burst, s.rate_ip_widget_per_min)
    if wait:
        raise _too_many(wait)

    with get_pool().connection() as conn:
        widget = widgets_repo.get_active_public(conn, body.widget_id)
    if widget is None:
        raise AppError(404, "not_found", "Widget not found or not active.")

    # 2. Per widget: many IPs together can't drown one customer's widget.
    wait = limiter.hit(f"w:{widget['id']}", s.rate_widget_burst, s.rate_widget_per_min)
    if wait:
        raise _too_many(wait)

    if widget["allowed_origins"] and (origin or "").lower() not in widget["allowed_origins"]:
        raise AppError(403, "origin_not_allowed", "This widget is not enabled for this website.")

    reason = spam_reason(body.fields, body.website)
    if reason:
        with transaction() as conn:
            repo.record_spam(conn, widget, reason)
        log.info("spam blocked: widget=%s reason=%s", widget["id"], reason)
        return {"status": "received", "id": str(uuid.uuid4()), "replayed": False}  # looks like success on purpose

    data = clean_fields(widget["fields"], body.fields)

    if idempotency_key:
        with get_pool().connection() as conn:
            existing = repo.find_by_idempotency_key(conn, widget["id"], idempotency_key)
        if existing:
            return {"status": "received", "id": str(existing["id"]), "replayed": True}

    flags = chaos.flags()
    down = {pos for pos, flag in ((0, "geo_a_down"), (1, "geo_b_down")) if flags[flag]}
    location = geo.enrich(ip, down)

    try:
        with transaction() as conn:
            row = repo.insert(conn, widget=widget, data=data, origin=origin,
                              idempotency_key=idempotency_key, geo=location)
            # Same transaction: the row and its side-effect job exist together or not at all.
            jobs_repo.enqueue(conn, NOTIFY_JOB, {"submission_id": str(row["id"])},
                              unique_key=f"{NOTIFY_JOB}:{row['id']}", max_attempts=s.job_max_attempts)
    except UniqueViolation:
        # Two retries raced past the replay check; the database kept exactly one.
        with get_pool().connection() as conn:
            existing = repo.find_by_idempotency_key(conn, widget["id"], idempotency_key)
        return {"status": "received", "id": str(existing["id"]), "replayed": True}

    log.info("stored submission %s widget=%s geo=%s", row["id"], widget["id"],
             location.provider if location else "none")
    return {"status": "received", "id": str(row["id"]), "replayed": False}
