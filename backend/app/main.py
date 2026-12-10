"""FastAPI application: starts the MQTT listener and serves the live API.

Run:  uvicorn app.main:app --host 0.0.0.0 --port 8000   (from backend/)
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from app.api.accounts import admin as users_router
from app.api.accounts import router as accounts_router
from app.api.routes import router as api_router
from app.api.settings import router as settings_router
from app.auth import SESSION_COOKIE, AuthMiddleware, LoginThrottle, user_for_token
from app.config import settings
from app.db import create_pool, migrate
from app.mqtt.listener import MqttListener
from app.services.ingest import RecordWriter, SensorRegistry, periodic
from app.security import hash_password
from app.services.live import LiveState

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("temphum")

STATIC_DIR = Path(__file__).resolve().parent / "static"
WS_RECHECK_S = 60      # how often an open live feed re-checks its sign-in


async def bootstrap_users(pool) -> bool:
    """Create the first System Admin from PORTAL_USERNAME / PORTAL_PASSWORD
    when there are no users yet. Returns True for open mode (no users and no
    password: development only)."""
    if await pool.fetchval("SELECT count(*) FROM users"):
        return False
    if not settings.portal_password:
        log.warning("No portal users and PORTAL_PASSWORD is not set: the portal is open to anyone who can reach it")
        return True
    pw_hash = await asyncio.to_thread(hash_password, settings.portal_password)
    await pool.execute(
        "INSERT INTO users (username, full_name, password_hash, role) VALUES ($1, NULL, $2, 'admin')"
        " ON CONFLICT DO NOTHING", settings.portal_username, pw_hash)
    log.info("Created the first System Admin %r from PORTAL_USERNAME / PORTAL_PASSWORD", settings.portal_username)
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await create_pool(settings.database_url)
    await migrate(pool)

    app.state.pool = pool
    app.state.auth_open = await bootstrap_users(pool)
    app.state.login_throttle = LoginThrottle()

    registry = SensorRegistry(pool)
    await registry.load()
    live = LiveState(settings)
    live.seed(await pool.fetch(
        "SELECT s.id, s.mac::text AS mac, s.device_id, s.name, host(s.ip) AS ip, s.location_id,"
        " s.read_interval_s, s.record_interval_min, s.simulated, s.connection_status, s.last_seen,"
        " s.temp_low, s.temp_high, s.hum_low, s.hum_high,"
        " coalesce(l.display_name, l.name, 'Unassigned') AS location"
        " FROM sensors s LEFT JOIN locations l ON l.id = s.location_id"
    ))
    live.load_settings(
        [r["mac"] for r in await pool.fetch("SELECT upper(mac::text) AS mac FROM sensors WHERE NOT enabled")],
        {r["id"]: r["shown"] for r in await pool.fetch("SELECT id, coalesce(display_name, name) AS shown FROM locations")},
    )
    writer = RecordWriter(pool, settings.write_buffer_max)
    listener = MqttListener(settings, registry, writer, live)

    app.state.pool, app.state.live, app.state.writer, app.state.listener = pool, live, writer, listener
    tasks = [
        asyncio.create_task(writer.run(), name="record-writer"),
        asyncio.create_task(periodic(registry.flush_last_seen, 60, "flush_last_seen"), name="last-seen"),
    ]
    if settings.mqtt_enabled:
        tasks.append(asyncio.create_task(listener.run(), name="mqtt-listener"))
    try:
        yield
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        try:
            await registry.flush_last_seen()
        except Exception:
            log.exception("Final last_seen flush failed")
        if writer.pending:
            log.warning("%d recorded readings not yet written at shutdown", writer.pending)
        await pool.close()


app = FastAPI(title="Temperature & Humidity Monitoring", lifespan=lifespan)
app.include_router(accounts_router)
app.include_router(users_router)
app.include_router(settings_router)
app.include_router(api_router)
app.add_middleware(AuthMiddleware)


@app.get("/api/health")
async def health():
    db_ok = True
    try:
        await app.state.pool.fetchval("SELECT 1")
    except Exception:
        db_ok = False
    listener, writer = app.state.listener, app.state.writer
    return {
        "mqtt_connected": listener.connected,
        "db_ok": db_ok,
        "messages": listener.messages,
        "invalid_messages": listener.invalid,
        "readings_written": writer.written,
        "readings_pending": writer.pending,
        "readings_dropped": writer.dropped,
        "sensors_live": len(app.state.live.snapshot()),
    }


@app.get("/api/live")
async def live_grouped():
    """Latest reading of every sensor, grouped by location."""
    return app.state.live.grouped()


@app.websocket("/ws/live")
async def ws_live(ws: WebSocket):
    """Sends {"type": "snapshot"} first, then one message per reading/status change."""
    await ws.accept()
    live: LiveState = app.state.live
    q = live.subscribe()
    try:
        await ws.send_json({"type": "snapshot", "groups": live.grouped()})
        token = ws.cookies.get(SESSION_COOKIE)
        while True:
            try:
                msg = await asyncio.wait_for(q.get(), WS_RECHECK_S)
            except asyncio.TimeoutError:
                # Signed out, deactivated or deleted meanwhile: end the feed
                if not app.state.auth_open and await user_for_token(app.state.pool, token) is None:
                    await ws.close(code=1008)
                    return
                continue
            if msg is None:          # dropped as a slow consumer
                await ws.close(code=1013)
                return
            await ws.send_json(msg)
    except WebSocketDisconnect:
        pass
    finally:
        live.unsubscribe(q)


class _DashboardFiles(StaticFiles):
    """The built dashboard (frontend/ -> app/static). Hashed files under
    /assets/ never change, so browsers may cache them for a year; index.html
    is always revalidated so a new release shows up on the next reload."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if path.startswith("assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache"
        return response


# Mounted last: API and WebSocket routes above take precedence
app.mount("/", _DashboardFiles(directory=STATIC_DIR, html=True), name="dashboard")
