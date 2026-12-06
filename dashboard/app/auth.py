"""Operator authentication for the whole dashboard (spec 0001).

One HTTP middleware wraps the app, so routes, mounts (/media, /static) and unknown paths are all
covered; per-route dependencies would miss the last two. Public: the about/privacy pages Google's
OAuth verification must reach, the one stylesheet they load, and /health (Docker healthcheck). Everything else needs the single operator's HTTP Basic credentials.
"""
import base64
import binascii
import logging
import secrets

from fastapi import Request
from fastapi.responses import PlainTextResponse

from shared.config import settings

logger = logging.getLogger("dashboard.auth")

# Exact files only under /static: anything added there later stays protected unless listed here.
PUBLIC_PATHS = frozenset({"/health", "/about", "/privacy", "/static/style.css"})
PUBLIC_PREFIXES = ("/about/", "/privacy/")
REALM = "YTSystem dashboard"


def is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def _challenge() -> PlainTextResponse:
    return PlainTextResponse(
        "Authentication required",
        status_code=401,
        headers={"WWW-Authenticate": f'Basic realm="{REALM}", charset="UTF-8"'},
    )


def _credentials(header: str) -> tuple[str, str] | None:
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "basic" or not token:
        return None
    try:
        decoded = base64.b64decode(token.strip(), validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    user, sep, password = decoded.partition(":")
    if not sep:
        return None
    return user, password


def is_authorized(header: str | None) -> bool:
    """Constant-time, case-sensitive; both values compared even when the first differs."""
    expected_user, expected_password = settings.dashboard_username, settings.dashboard_password
    if not expected_user or not expected_password:
        logger.warning("dashboard authentication is not configured (DASHBOARD_USERNAME/DASHBOARD_PASSWORD); refusing")
        return False
    given = _credentials(header or "")
    if given is None:
        return False
    user_ok = secrets.compare_digest(given[0].encode(), expected_user.encode())
    password_ok = secrets.compare_digest(given[1].encode(), expected_password.encode())
    return user_ok and password_ok


async def require_operator(request: Request, call_next):
    if is_public(request.url.path) or is_authorized(request.headers.get("authorization")):
        return await call_next(request)
    return _challenge()
