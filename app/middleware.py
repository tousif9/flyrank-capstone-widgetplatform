"""CORS for the public paths only.

The widget runs on sites we don't control, so its endpoints answer any origin (no cookies are
used, so "*" is safe). The owner API gets no CORS headers at all: a browser on another origin
cannot call it, even with a stolen key in a script.
"""
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

PUBLIC_PREFIXES = ("/submissions", "/widgets/", "/widget.js", "/static/")

CORS_HEADERS = {
    "Access-Control-Allow-Origin": "*",
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Idempotency-Key",
    "Access-Control-Expose-Headers": "Retry-After, ETag",
    "Access-Control-Max-Age": "600",  # browsers may reuse a preflight answer for 10 minutes
}


def is_public(path: str) -> bool:
    return path.startswith(PUBLIC_PREFIXES)


class PublicCORSMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if not is_public(request.url.path):
            return await call_next(request)
        if request.method == "OPTIONS":  # the preflight: "may this origin POST JSON here?"
            return Response(status_code=204, headers=CORS_HEADERS)
        response = await call_next(request)
        response.headers.update(CORS_HEADERS)
        return response
