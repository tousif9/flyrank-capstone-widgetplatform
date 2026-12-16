"""Spam controls. A positive result is answered exactly like a success, so a bot learns nothing."""
import re

LINK = re.compile(r"https?://|www\.", re.IGNORECASE)
MAX_LINKS = 2

def spam_reason(fields: dict[str, str], honeypot_value: str) -> str | None:
    if honeypot_value.strip():
        return "honeypot"  # the hidden 'website' input was filled: humans never see it, bots fill everything
    if sum(len(LINK.findall(v)) for v in fields.values()) > MAX_LINKS:
        return "too_many_links"  # lead forms rarely need links; link-stuffing is classic comment spam
    return None

