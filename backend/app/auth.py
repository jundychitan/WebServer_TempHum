"""Portal login: users with roles, cookie sessions, login throttling.

- Pages and their static files are public (they hold no data). Everything
  under /api and /ws needs a signed-in user, except the paths in OPEN_PATHS.
- The browser keeps a random session token in an HttpOnly, SameSite=Strict
  cookie (Secure over HTTPS). The database stores only its SHA-256.
- A session ends after SESSION_IDLE without use, after SESSION_MAX in any
  case, at sign-out, or when the user is deactivated, deleted or has their
  password reset. Role changes apply to the next request.
- Open mode (development only): with no users in the database and no
  PORTAL_PASSWORD, every request acts as a System Admin, as before.
"""
from __future__ import annotations

import time
from datetime import timedelta
from http.cookies import SimpleCookie
from typing import Any

from fastapi import Depends, HTTPException, Request

from app.permissions import allowed
from app.security import token_hash

SESSION_COOKIE = "temphum_session"
SESSION_IDLE = timedelta(days=7)
SESSION_MAX = timedelta(days=30)
TOUCH_EVERY = timedelta(minutes=5)

OPEN_PATHS = {"/api/health", "/api/auth/login", "/api/auth/logout", "/api/auth/me"}
OPEN_USER = {"id": None, "username": "admin", "full_name": "Open mode (no login)", "role": "admin", "open": True}

_SESSION_SQL = """
    SELECT u.id, u.username, u.full_name, u.role::text AS role,
           s.last_used < now() - $2::interval AS touch
    FROM user_sessions s JOIN users u ON u.id = s.user_id
    WHERE s.token_hash = $1 AND s.expires_at > now() AND u.active
"""
_TOUCH_SQL = """
    UPDATE user_sessions SET last_used = now(),
           expires_at = least(now() + $2::interval, created_at + $3::interval)
    WHERE token_hash = $1
"""


def _cookie(headers: list[tuple[bytes, bytes]]) -> str | None:
    for name, value in headers:
        if name == b"cookie":
            c = SimpleCookie()
            try:
                c.load(value.decode("latin-1"))
            except Exception:
                return None
            if SESSION_COOKIE in c:
                return c[SESSION_COOKIE].value
    return None


async def user_for_token(pool, token: str | None) -> dict[str, Any] | None:
    if not token:
        return None
    th = token_hash(token)
    row = await pool.fetchrow(_SESSION_SQL, th, TOUCH_EVERY)
    if row is None:
        return None
    if row["touch"]:
        await pool.execute(_TOUCH_SQL, th, SESSION_IDLE, SESSION_MAX)
    return {"id": row["id"], "username": row["username"], "full_name": row["full_name"], "role": row["role"]}


class AuthMiddleware:
    """Resolves the signed-in user for /api and /ws requests and rejects
    anonymous ones. The user is available as request.state.user."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "")
        if scope["type"] not in ("http", "websocket") or not (path.startswith("/api") or path.startswith("/ws")):
            return await self.app(scope, receive, send)
        state = scope["app"].state
        if getattr(state, "auth_open", False):
            user = OPEN_USER
        else:
            user = await user_for_token(state.pool, _cookie(scope.get("headers", [])))
        scope.setdefault("state", {})["user"] = user
        if user is not None or path in OPEN_PATHS:
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            # Closing before accept makes the server answer the handshake with 403
            return await send({"type": "websocket.close", "code": 1008})
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"content-type", b"application/json")]})
        await send({"type": "http.response.body", "body": b'{"detail":"Sign in required"}'})


def current_user(request: Request) -> dict[str, Any]:
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(401, "Sign in required")
    return user


def require(permission: str):
    """Route dependency: 403 unless the user's role grants `permission`."""
    def check(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
        if not allowed(user["role"], permission):
            raise HTTPException(403, "Your role does not allow this")
        return user
    return check


class LoginThrottle:
    """Slows down password guessing: after FREE failed attempts for a user
    name, each further attempt must wait, doubling up to MAX_WAIT seconds.
    A successful login clears the count. Kept in memory (one process)."""

    FREE, BASE_WAIT, MAX_WAIT, FORGET_AFTER = 5, 30, 900, 3600

    def __init__(self) -> None:
        self._fails: dict[str, tuple[int, float]] = {}   # name -> (count, last failure time)

    def wait_s(self, username: str, now: float | None = None) -> int:
        now = time.monotonic() if now is None else now
        count, last = self._fails.get(username.lower(), (0, 0.0))
        if count < self.FREE or now - last > self.FORGET_AFTER:
            return 0
        wait = min(self.BASE_WAIT * 2 ** (count - self.FREE), self.MAX_WAIT)
        return max(0, int(last + wait - now + 0.999))

    def failed(self, username: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        key = username.lower()
        count, last = self._fails.get(key, (0, 0.0))
        if now - last > self.FORGET_AFTER:
            count = 0
        self._fails[key] = (count + 1, now)
        if len(self._fails) > 10_000:                   # bound memory under a spray of names
            self._fails.clear()

    def succeeded(self, username: str) -> None:
        self._fails.pop(username.lower(), None)
