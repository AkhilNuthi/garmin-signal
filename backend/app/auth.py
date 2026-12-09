"""Optional local password: hashing, signed session cookies, login backoff and the API guard.

Off by default. When a password is set, every ``/api/*`` request needs a valid session
cookie, except the health check, the auth status and the login itself. The ML worker
keeps working headlessly: ``/api/v1/*`` also accepts its ``Authorization: Bearer`` token.

A session cookie is ``<expiry>.<hmac>``, signed with a random key kept in the ``secrets``
table. The signature also covers the stored password hash (which embeds a fresh salt),
so changing or removing the password invalidates every existing session.
"""
from __future__ import annotations

import hashlib
import hmac
import math
import secrets
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse

from . import config, settings_store
from .database import connection
from .observability import logger

COOKIE_NAME = "signal_session"
SESSION_SECONDS = 30 * 24 * 3600
MIN_PASSWORD_LENGTH = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}
_OPEN_PATHS = frozenset({"/api/health", "/api/auth/status", "/api/auth/login"})


# --- password hashing ------------------------------------------------------------------------

def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, expected = stored.split("$")
        if scheme != "scrypt":
            return False
        digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p))
    except ValueError:
        return False
    return hmac.compare_digest(digest.hex(), expected)


# --- sessions --------------------------------------------------------------------------------

def _signature(expires: int, stored_hash: str) -> str:
    key = settings_store.session_signing_key().encode()
    return hmac.new(key, f"{expires}|{stored_hash}".encode(), hashlib.sha256).hexdigest()


def new_session(stored_hash: str) -> str:
    expires = int(time.time()) + SESSION_SECONDS
    return f"{expires}.{_signature(expires, stored_hash)}"


def session_valid(token: str | None, stored_hash: str) -> bool:
    expires, _, signature = (token or "").partition(".")
    if not expires.isdigit() or int(expires) < time.time():
        return False
    return hmac.compare_digest(signature, _signature(int(expires), stored_hash))


def authenticated(request: Request) -> bool:
    """True when no password is set, or the request carries a valid session cookie."""
    stored = settings_store.password_hash()
    return not stored or session_valid(request.cookies.get(COOKIE_NAME), stored)


# --- ML worker token -------------------------------------------------------------------------

def ml_bearer_ok(authorization: str | None) -> bool:
    """Does ``Authorization: Bearer <token>`` match the ML ingest token? The only place auth reads that token."""
    token = settings_store.ml_ingest_token()
    scheme, _, supplied = (authorization or "").partition(" ")
    return bool(token) and scheme.lower() == "bearer" and hmac.compare_digest(supplied.strip().encode(), token.encode())


def agent_bearer_ok(authorization: str | None) -> bool:
    """Does ``Authorization: Bearer <token>`` match the MCP agent token?"""
    token = settings_store.agent_token()
    scheme, _, supplied = (authorization or "").partition(" ")
    return bool(token) and scheme.lower() == "bearer" and hmac.compare_digest(supplied.strip().encode(), token.encode())


def is_private_mcp(path: str) -> bool:
    return path == "/mcp" or path.startswith("/mcp/")


# --- login backoff ---------------------------------------------------------------------------

def _clock() -> float:
    return time.monotonic()  # module-level so tests can fast-forward


class LoginThrottle:
    """After FREE_ATTEMPTS wrong passwords in a row, lock logins for 30 s, then 60 s, 120 s ... up to an hour.

    One counter for the whole app: there is a single user, and per-address counters would not stop
    someone who can change address. A correct password resets it.
    """

    FREE_ATTEMPTS = 5
    BASE_SECONDS = 30
    MAX_SECONDS = 3600

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        self.failures = 0
        self.locked_until = 0.0

    def retry_after(self) -> int:
        """Seconds until the next attempt is allowed (0 = now)."""
        # round first: (t + 30) - t can come out as 30.000000000004 and ceil would report 31
        return max(0, math.ceil(round(self.locked_until - _clock(), 6)))

    def failed(self) -> None:
        with self._lock:
            self.failures += 1
            extra = self.failures - self.FREE_ATTEMPTS
            if extra >= 0:
                self.locked_until = _clock() + min(self.MAX_SECONDS, self.BASE_SECONDS * 2**extra)


throttle = LoginThrottle()


# --- middleware and startup ------------------------------------------------------------------

# In demo-only mode (a public showcase) these are the only writes allowed, and these reads stay closed.
_DEMO_ONLY_WRITES = frozenset({"/api/ask", "/api/ask/stream"})
_DEMO_ONLY_CLOSED = ("/api/backup", "/api/logs", "/api/v1/", "/api/agent/", "/api/ask/memory", "/mcp")


def demo_only_blocked(request: Request) -> bool:
    path = request.url.path
    if path == "/mcp" or path.startswith(_DEMO_ONLY_CLOSED):
        return True
    return path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS") and path not in _DEMO_ONLY_WRITES


async def require_session(request: Request, call_next):
    """Reject /api requests without a session while a password is set. Static files stay open (the SPA shows a lock screen)."""
    path = request.url.path
    if config.demo_only() and demo_only_blocked(request):
        return JSONResponse(status_code=403, content={"detail": "This is a read-only demo of Signal."})
    # MCP over your own data always needs the agent token, password or not: it's a machine interface.
    if is_private_mcp(path) and request.method != "OPTIONS" and not agent_bearer_ok(request.headers.get("authorization")):
        return JSONResponse(status_code=401, content={"detail": "Missing or invalid agent token (Settings → AI assistants)."},
                            headers={"WWW-Authenticate": "Bearer"})
    guarded = (path == "/api" or path.startswith("/api/")) and path not in _OPEN_PATHS and request.method != "OPTIONS"
    ml_worker = path.startswith("/api/v1/") and ml_bearer_ok(request.headers.get("authorization"))
    if guarded and not ml_worker and not authenticated(request):
        return JSONResponse(status_code=401, content={"detail": "Sign in to continue."})
    return await call_next(request)


def reset_password_if_requested() -> None:
    """Forgotten password: start once with SIGNAL_RESET_PASSWORD=1 to turn the password off."""
    if not config.reset_password_requested():
        return
    with connection() as db:
        settings_store.clear_password(db)
    logger.warning("SIGNAL_RESET_PASSWORD is set: the app password has been removed. Unset it and restart.")
