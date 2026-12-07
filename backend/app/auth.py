"""Portal password protection (HTTP Basic auth) for pages, API and WebSocket.

Enabled when PORTAL_PASSWORD is set. The browser shows its own login prompt
and then sends the credentials with every request, including the WebSocket
handshake. /api/health stays open for monitoring (it shows counts only).

Without HTTPS the password is sent unencrypted (base64), like the device web
pages. Add HTTPS (e.g. Caddy) before exposing the portal widely.
"""
from __future__ import annotations

import base64
import binascii
import secrets

OPEN_PATHS = {"/api/health"}


class BasicAuthMiddleware:
    def __init__(self, app, username: str, password: str, realm: str = "Temperature & Humidity Portal"):
        self.app = app
        self._user = username.encode()
        self._password = password.encode()
        self._challenge = f'Basic realm="{realm}", charset="UTF-8"'.encode()

    def _authorized(self, scope) -> bool:
        for name, value in scope.get("headers", []):
            if name == b"authorization":
                scheme, _, encoded = value.partition(b" ")
                if scheme.lower() != b"basic":
                    return False
                try:
                    user, _, password = base64.b64decode(encoded.strip(), validate=True).partition(b":")
                except (binascii.Error, ValueError):
                    return False
                # Compare both parts without short-circuiting on the user name
                ok_user = secrets.compare_digest(user, self._user)
                ok_password = secrets.compare_digest(password, self._password)
                return ok_user and ok_password
        return False

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket") or scope["path"] in OPEN_PATHS or self._authorized(scope):
            return await self.app(scope, receive, send)
        if scope["type"] == "websocket":
            # Closing before accept makes the server answer the handshake with 403
            return await send({"type": "websocket.close", "code": 1008})
        await send({
            "type": "http.response.start", "status": 401,
            "headers": [(b"www-authenticate", self._challenge), (b"content-type", b"text/plain; charset=utf-8")],
        })
        await send({"type": "http.response.body", "body": b"Login required"})
