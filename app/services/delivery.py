"""Widget delivery: a tiny loader, a versioned bundle, and per-widget config.

The bundle URL contains a hash of its own (minified) content, so it can be cached for a year:
a new release changes the bytes, the bytes change the hash, the hash changes the URL. The loader
is the only file that must stay short-lived, because it is what points at the current bundle.
"""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

from rjsmin import jsmin

from app.config import get_settings

SOURCE = Path(__file__).resolve().parent.parent / "static" / "widget.js"

LOADER_MAX_AGE = 300           # 5 min: how long until a new bundle version reaches every site
BUNDLE_MAX_AGE = 31_536_000    # 1 year + immutable: the URL changes whenever the content does
CONFIG_MAX_AGE = 60            # 1 min: owner edits show up quickly, but floods hit the cache


@lru_cache
def bundle() -> tuple[bytes, str]:
    code = jsmin(SOURCE.read_text()).encode()
    return code, hashlib.sha256(code).hexdigest()[:12]


def bundle_url() -> str:
    _, version = bundle()
    return f"{get_settings().public_base_url.rstrip('/')}/static/widget.{version}.js"


def loader_js() -> bytes:
    # Queues this <script> element, then loads the bundle once per page, however many widgets it has.
    return (
        "(function(){var s=document.currentScript;if(!s)return;"
        "if(window.WidgetPlatform&&window.WidgetPlatform.mount){window.WidgetPlatform.mount(s);return}"
        "(window.__wpQueue=window.__wpQueue||[]).push(s);"
        "if(document.querySelector('script[data-wp-bundle]'))return;"
        "var b=document.createElement('script');b.src=" + json.dumps(bundle_url()) + ";b.async=true;"
        "b.setAttribute('data-wp-bundle','');document.head.appendChild(b)})();"
    ).encode()


def public_config(widget: dict) -> dict:
    """Only what the browser needs to render and submit: no tenant, no allowed origins, no timestamps."""
    return {
        "id": widget["id"],
        "type": widget["type"],
        "title": widget["title"],
        "description": widget["description"],
        "fields": [{k: f[k] for k in ("name", "label", "type", "required", "max_length", "placeholder")}
                   for f in widget["fields"]],
        "button_text": widget["button_text"],
        "display": widget["display"],
        "submit_url": f"{get_settings().public_base_url.rstrip('/')}/submissions",
    }


def etag_for(payload: bytes) -> str:
    return '"' + hashlib.sha256(payload).hexdigest()[:16] + '"'
