"""The side effect: tell the widget owner about a new lead. Runs in the worker, never in a request."""
import logging
import smtplib
from email.message import EmailMessage

from app.config import get_settings
from app.db import transaction
from app.repositories import submissions as repo
from app.services import chaos

log = logging.getLogger("email")


class EmailFailed(Exception):
    pass


def build_message(sub: dict) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = f"New submission: {sub['widget_title']}"
    msg["From"] = get_settings().email_from
    msg["To"] = sub["owner_email"]
    lines = [f"{k}: {v}" for k, v in sub["data"].items()]
    where = ", ".join(x for x in (sub.get("city"), sub.get("country")) if x) or "unknown location"
    msg.set_content(
        f"New submission on '{sub['widget_title']}' ({sub['widget_id']}) from {where}.\n\n"
        + "\n".join(lines) + f"\n\nReceived {sub['created_at']:%Y-%m-%d %H:%M UTC}."
    )
    return msg


def send(msg: EmailMessage) -> None:
    s = get_settings()
    if chaos.flags()["email_fail"]:
        raise EmailFailed("email provider unavailable (chaos switch email_fail is on)")
    if s.email_backend == "console":
        # Logs the envelope only: the lead's details stay out of the logs.
        log.info("[console email] to=%s subject=%r (%d chars)", msg["To"], msg["Subject"], len(msg.get_content()))
        return
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=5) as smtp:
            if s.smtp_username:
                smtp.starttls()
                smtp.login(s.smtp_username, s.smtp_password)
            smtp.send_message(msg)
    except (OSError, smtplib.SMTPException) as exc:
        raise EmailFailed(f"SMTP error: {type(exc).__name__}") from exc
    log.info("email sent to=%s subject=%r", msg["To"], msg["Subject"])


def notify_owner(payload: dict) -> None:
    """Idempotent: if this submission was already notified (a retried job), nothing is sent twice."""
    with transaction() as conn:
        sub = repo.get_for_notification(conn, payload["submission_id"])
    if sub is None or sub["notified_at"] is not None:
        return
    send(build_message(sub))
    with transaction() as conn:
        repo.mark_notified(conn, sub["id"])
