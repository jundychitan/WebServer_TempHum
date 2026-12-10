"""Sign-in, roles and user management.

Unit tests always run; the integration tests need TEST_DATABASE_URL (the
database is wiped), like test_api.py.
"""
import asyncio
import os

import asyncpg
import pytest

from app.auth import LoginThrottle
from app.permissions import EXPORT, SENSORS_EDIT, USERS_MANAGE, VIEW, allowed
from app.security import hash_password, verify_password

DSN = os.environ.get("TEST_DATABASE_URL")
ADMIN_PW = "first-admin-pass"


# ---- unit --------------------------------------------------------------------
def test_password_hash_roundtrip():
    h = hash_password("correct horse")
    assert h.startswith("scrypt$") and "correct" not in h
    assert verify_password("correct horse", h)
    assert not verify_password("correct hors", h)
    assert hash_password("correct horse") != h          # salted
    assert not verify_password("x", "garbage")


def test_role_permissions():
    assert all(allowed("admin", p) for p in (VIEW, EXPORT, SENSORS_EDIT, USERS_MANAGE))
    assert allowed("manager", SENSORS_EDIT) and not allowed("manager", USERS_MANAGE)
    assert allowed("engineer", EXPORT) and not allowed("engineer", SENSORS_EDIT)
    assert not allowed(None, VIEW) and not allowed("root", VIEW)


def test_login_throttle():
    t = LoginThrottle()
    for i in range(5):
        assert t.wait_s("Bob", now=100.0 + i) == 0
        t.failed("Bob", now=100.0 + i)
    assert t.wait_s("bob", now=105.0) == 29                # 30 s after the 5th failure
    assert t.wait_s("bob", now=135.0) == 0
    t.failed("bob", now=135.0)
    assert t.wait_s("bob", now=135.0) == 60                # doubles
    t.succeeded("BOB")
    assert t.wait_s("bob", now=136.0) == 0


# ---- integration ---------------------------------------------------------------
async def _wipe():
    conn = await asyncpg.connect(DSN)
    try:
        await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    finally:
        await conn.close()


async def _seed_sensor():
    conn = await asyncpg.connect(DSN)
    try:
        await conn.execute("""
            INSERT INTO locations (name) VALUES ('Server Room');
            INSERT INTO sensors (mac, device_id, location_id, ip) VALUES ('A4:CF:00:00:00:01', 'A4CF00000001', 1, '192.168.1.50');
        """)
    finally:
        await conn.close()


@pytest.fixture(scope="module")
def app_client():
    if not DSN:
        pytest.skip("TEST_DATABASE_URL not set")
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app

    saved = settings.database_url, settings.mqtt_enabled, settings.portal_username, settings.portal_password
    settings.database_url, settings.mqtt_enabled = DSN, False
    settings.portal_username, settings.portal_password = "admin", ADMIN_PW
    asyncio.run(_wipe())
    try:
        with TestClient(app) as c:
            asyncio.run(_seed_sensor())
            yield c, c
    finally:
        settings.database_url, settings.mqtt_enabled, settings.portal_username, settings.portal_password = saved


class Browser:
    """One signed-in browser: its own session cookie on the shared test client
    (the client must stay on the app's event loop)."""

    def __init__(self, client):
        self.c, self.token = client, None

    def _call(self, method, url, **kw):
        self.c.cookies.clear()
        headers = {"cookie": f"temphum_session={self.token}"} if self.token else {}
        r = self.c.request(method, url, headers=headers, **kw)
        if "temphum_session=" in r.headers.get("set-cookie", ""):
            self.token = r.cookies.get("temphum_session") or None
        self.c.cookies.clear()
        return r

    def get(self, url, **kw): return self._call("GET", url, **kw)
    def post(self, url, **kw): return self._call("POST", url, **kw)
    def patch(self, url, **kw): return self._call("PATCH", url, **kw)
    def delete(self, url, **kw): return self._call("DELETE", url, **kw)

    def websocket_connect(self, url):
        self.c.cookies.clear()
        return self.c.websocket_connect(url, headers={"cookie": f"temphum_session={self.token}"})


def _login(app, username, password):
    b = Browser(app)
    r = b.post("/api/auth/login", json={"username": username, "password": password})
    return b, r


def test_anonymous_is_rejected_but_pages_load(app_client):
    app, c = app_client
    assert c.get("/api/sensors").status_code == 401
    assert c.get("/api/auth/me").status_code == 401
    assert c.get("/api/health").status_code == 200
    assert c.get("/").status_code == 200               # the sign-in page itself
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with c.websocket_connect("/ws/live") as ws:
            ws.receive_json()


def test_first_admin_from_portal_password(app_client):
    app, _ = app_client
    c, r = _login(app, "ADMIN", ADMIN_PW)              # user names ignore case
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "admin" and "users.manage" in r.json()["permissions"]
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie
    assert c.get("/api/sensors").status_code == 200
    with c.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["type"] == "snapshot"
    _, bad = _login(app, "admin", "wrong-password")
    assert bad.status_code == 401
    _, nobody = _login(app, "nobody", "whatever-pass")
    assert nobody.status_code == 401 and nobody.json() == bad.json()


def test_roles_and_user_management(app_client):
    app, _ = app_client
    admin, _ = _login(app, "admin", ADMIN_PW)
    for name, role in (("fm.cruz", "manager"), ("eng.reyes", "engineer")):
        r = admin.post("/api/users", json={"username": name, "full_name": name.title(), "role": role,
                                           "password": f"{name}-pass"})
        assert r.status_code == 201, r.text
    assert admin.post("/api/users", json={"username": "FM.CRUZ", "role": "engineer", "password": "12345678"}).status_code == 409
    assert admin.post("/api/users", json={"username": "x", "role": "engineer", "password": "short"}).status_code == 422
    users = {u["username"]: u for u in admin.get("/api/users").json()}
    assert users["fm.cruz"]["role_label"] == "Facilities Manager"

    mgr, r = _login(app, "fm.cruz", "fm.cruz-pass")
    assert r.json()["permissions"] == ["export", "sensors.edit", "view"]
    eng, r = _login(app, "eng.reyes", "eng.reyes-pass")
    assert r.json()["permissions"] == ["export", "view"]

    # Everyone reads and exports
    for c in (admin, mgr, eng):
        assert c.get("/api/sensors").status_code == 200
        rng = {"from": "2026-01-01T00:00", "to": "2026-01-02T00:00"}
        assert c.get("/api/readings", params=rng).status_code == 200
        assert c.get("/api/export.xlsx", params=rng).status_code == 200
    # Settings: admin and manager only
    assert eng.patch("/api/sensors/1/settings", json={"enabled": False}).status_code == 403
    assert eng.patch("/api/locations/1", json={"display_name": "SR"}).status_code == 403
    assert mgr.patch("/api/locations/1", json={"display_name": "  Server Room A  "}).json()["display_name"] == "Server Room A"
    assert mgr.patch("/api/sensors/1/settings", json={"enabled": False}).status_code == 200
    assert mgr.get("/api/sensors").json() == []
    assert mgr.get("/api/sensors?include_disabled=true").json()[0]["ip"] == "192.168.1.50"
    assert admin.patch("/api/sensors/1/settings", json={"enabled": True}).status_code == 200
    # User management: admin only
    assert mgr.get("/api/users").status_code == 403
    assert eng.post("/api/users", json={"username": "evil", "role": "admin", "password": "12345678"}).status_code == 403

    eng_id = users["eng.reyes"]["id"]
    # Role change applies to the next request of an existing session
    assert admin.patch(f"/api/users/{eng_id}", json={"role": "manager"}).json()["role"] == "manager"
    assert eng.patch("/api/locations/1", json={"display_name": None}).status_code == 200
    # Deactivating signs the user out everywhere
    assert admin.patch(f"/api/users/{eng_id}", json={"active": False}).status_code == 200
    assert eng.get("/api/sensors").status_code == 401
    assert _login(app, "eng.reyes", "eng.reyes-pass")[1].status_code == 401
    # Password reset by the admin
    admin.patch(f"/api/users/{eng_id}", json={"active": True, "password": "brand-new-pass"})
    assert _login(app, "eng.reyes", "eng.reyes-pass")[1].status_code == 401
    assert _login(app, "eng.reyes", "brand-new-pass")[1].status_code == 200

    actions = [a["action"] for a in admin.get("/api/audit").json()]
    assert {"user.create", "user.update", "sensor.update", "location.update", "login", "login.failed"} <= set(actions)


def test_admin_safety_rules(app_client):
    app, _ = app_client
    admin, r = _login(app, "admin", ADMIN_PW)
    me = r.json()["id"]
    assert admin.patch(f"/api/users/{me}", json={"role": "engineer"}).status_code == 409
    assert admin.patch(f"/api/users/{me}", json={"active": False}).status_code == 409
    assert admin.delete(f"/api/users/{me}").status_code == 409
    assert admin.patch(f"/api/users/{me}", json={"full_name": "Site Admin"}).status_code == 200
    # A second admin can be removed; the last one cannot be demoted by anyone
    r = admin.post("/api/users", json={"username": "admin2", "role": "admin", "password": "admin2-pass"})
    a2 = r.json()["id"]
    second, _ = _login(app, "admin2", "admin2-pass")
    assert second.patch(f"/api/users/{me}", json={"role": "manager"}).status_code == 200
    assert admin.get("/api/users").status_code == 403                    # now a manager
    assert second.patch(f"/api/users/{me}", json={"role": "admin"}).status_code == 200
    assert admin.delete(f"/api/users/{a2}").status_code == 200
    assert second.get("/api/auth/me").status_code == 401                  # deleted: signed out


def test_change_own_password_and_logout(app_client):
    app, _ = app_client
    admin, _ = _login(app, "admin", ADMIN_PW)
    other, _ = _login(app, "admin", ADMIN_PW)
    assert admin.post("/api/auth/password", json={"current_password": "nope", "new_password": "next-admin-pass"}).status_code == 400
    assert admin.post("/api/auth/password", json={"current_password": ADMIN_PW, "new_password": "short"}).status_code == 422
    assert admin.post("/api/auth/password", json={"current_password": ADMIN_PW, "new_password": "next-admin-pass"}).status_code == 200
    assert admin.get("/api/auth/me").status_code == 200                   # this browser stays signed in
    assert other.get("/api/auth/me").status_code == 401                   # the others are signed out
    assert admin.post("/api/auth/logout").status_code == 200
    assert admin.get("/api/auth/me").status_code == 401
    assert _login(app, "admin", "next-admin-pass")[1].status_code == 200
