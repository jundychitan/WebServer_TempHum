"""Persistence of sensors, recorded readings and connection events.

Design notes
- Sensor metadata is upserted only when it changes (first message, new
  location/IP/limits/intervals), not on every 10 s live message.
- last_seen is flushed for all sensors in one statement every 60 s.
- Recorded readings go through a bounded in-memory queue and are written in
  batches, so a short database outage does not lose them and MQTT handling
  never waits on the database.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

import asyncpg

from app.mqtt.payload import DevicePayload

log = logging.getLogger(__name__)


@dataclass
class _SensorCache:
    sensor_id: int
    meta: tuple
    last_seen: datetime


def _meta(p: DevicePayload, base_topic: str, location_id: int) -> tuple:
    lim = p.limits
    return (
        p.device_id, base_topic, location_id, p.ip,
        lim.temperature.low, lim.temperature.high, lim.humidity.low, lim.humidity.high,
        p.interval_s, p.record_interval_min, p.simulated, p.name,
    )


class SensorRegistry:
    """Maps MAC -> sensors.id and keeps the sensors table up to date."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool
        self._sensors: dict[str, _SensorCache] = {}
        self._locations: dict[str, int] = {}
        self.base_to_mac: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def load(self) -> None:
        async with self._pool.acquire() as conn:
            for r in await conn.fetch("SELECT id, name FROM locations"):
                self._locations[r["name"]] = r["id"]
            for r in await conn.fetch("SELECT mac::text AS mac, mqtt_base_topic FROM sensors"):
                if r["mqtt_base_topic"]:
                    self.base_to_mac[r["mqtt_base_topic"]] = r["mac"].upper()

    async def _location_id(self, conn: asyncpg.Connection, name: str) -> int:
        if name not in self._locations:
            self._locations[name] = await conn.fetchval(
                "INSERT INTO locations (name) VALUES ($1) "
                "ON CONFLICT (name) DO UPDATE SET name = EXCLUDED.name RETURNING id",
                name,
            )
        return self._locations[name]

    def location_id_cached(self, name: str) -> int | None:
        return self._locations.get(name)

    async def ensure(self, p: DevicePayload, base_topic: str, now: datetime) -> int:
        """Return sensors.id for this payload, inserting/updating the row if needed."""
        self.base_to_mac[base_topic] = p.mac
        cached = self._sensors.get(p.mac)
        loc_id = self._locations.get(p.location)
        if cached and loc_id is not None and cached.meta == _meta(p, base_topic, loc_id):
            cached.last_seen = now
            return cached.sensor_id

        async with self._lock, self._pool.acquire() as conn:
            loc_id = await self._location_id(conn, p.location)
            meta = _meta(p, base_topic, loc_id)
            sensor_id = await conn.fetchval(
                """
                INSERT INTO sensors (mac, device_id, mqtt_base_topic, location_id, ip,
                                     temp_low, temp_high, hum_low, hum_high,
                                     read_interval_s, record_interval_min, simulated, name,
                                     connection_status, status_changed_at, first_seen, last_seen)
                VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12, $13, 'online', $14, $14, $14)
                ON CONFLICT (mac) DO UPDATE SET
                    device_id = EXCLUDED.device_id, mqtt_base_topic = EXCLUDED.mqtt_base_topic,
                    location_id = EXCLUDED.location_id, ip = EXCLUDED.ip,
                    temp_low = EXCLUDED.temp_low, temp_high = EXCLUDED.temp_high,
                    hum_low = EXCLUDED.hum_low, hum_high = EXCLUDED.hum_high,
                    read_interval_s = EXCLUDED.read_interval_s,
                    record_interval_min = EXCLUDED.record_interval_min,
                    simulated = EXCLUDED.simulated, name = EXCLUDED.name,
                    last_seen = EXCLUDED.last_seen
                RETURNING id
                """,
                p.mac, *meta, now,
            )
            self._sensors[p.mac] = _SensorCache(sensor_id, meta, now)
            log.info("Sensor %s (%s) registered/updated, name %r, location %r", p.mac, sensor_id, p.name, p.location)
            return sensor_id

    def cached_id(self, mac: str) -> int | None:
        c = self._sensors.get(mac)
        return c.sensor_id if c else None

    async def flush_last_seen(self) -> None:
        if not self._sensors:
            return
        ids = [c.sensor_id for c in self._sensors.values()]
        seen = [c.last_seen for c in self._sensors.values()]
        await self._pool.execute(
            "UPDATE sensors s SET last_seen = v.seen FROM unnest($1::int[], $2::timestamptz[]) AS v(id, seen) "
            "WHERE s.id = v.id AND s.last_seen < v.seen",
            ids, seen,
        )

    async def set_connection(self, mac: str, status: str, now: datetime) -> None:
        """Record an online/offline change (from <base>/status). No-op if unchanged."""
        async with self._pool.acquire() as conn, conn.transaction():
            row = await conn.fetchrow(
                "UPDATE sensors SET connection_status = $2, status_changed_at = $3 "
                "WHERE mac = $1::macaddr AND connection_status IS DISTINCT FROM $2 RETURNING id",
                mac, status, now,
            )
            if row:
                await conn.execute(
                    "INSERT INTO sensor_events (sensor_id, ts, event) VALUES ($1, $2, $3)",
                    row["id"], now, status,
                )


class RecordWriter:
    """Batches recorded readings into the readings table, retrying on failure."""

    INSERT_SQL = """
        INSERT INTO readings (sensor_id, ts, location_id, temperature, humidity,
                              temperature_status, humidity_status, ts_from_device,
                              received_at, rssi, simulated)
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11)
        ON CONFLICT (sensor_id, ts) DO NOTHING
    """

    def __init__(self, pool: asyncpg.Pool, max_buffer: int) -> None:
        self._pool = pool
        self._queue: asyncio.Queue[tuple] = asyncio.Queue(maxsize=max_buffer)
        self.written = 0
        self.dropped = 0

    @property
    def pending(self) -> int:
        return self._queue.qsize()

    def submit(self, row: tuple) -> None:
        try:
            self._queue.put_nowait(row)
        except asyncio.QueueFull:
            self.dropped += 1
            log.error("Record buffer full (%d) - reading dropped", self._queue.maxsize)

    async def run(self) -> None:
        backoff = 1.0
        while True:
            batch = [await self._queue.get()]
            while not self._queue.empty() and len(batch) < 500:
                batch.append(self._queue.get_nowait())
            while True:
                try:
                    await self._pool.executemany(self.INSERT_SQL, batch)
                    self.written += len(batch)
                    backoff = 1.0
                    break
                except (OSError, asyncpg.PostgresConnectionError, asyncpg.InterfaceError,
                        asyncio.TimeoutError) as e:
                    # Database unreachable: keep the batch and retry
                    log.warning("DB write failed (%s); retrying %d rows in %.0fs", e, len(batch), backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, 60)
                except asyncpg.PostgresError:
                    # Data error: write rows one by one so a single bad row can't block the rest
                    log.exception("Batch insert failed; retrying row by row")
                    for row in batch:
                        try:
                            await self._pool.execute(self.INSERT_SQL, *row)
                            self.written += 1
                        except asyncpg.PostgresError:
                            self.dropped += 1
                            log.exception("Rejected reading row %r", row)
                    break


async def periodic(coro_fn, interval_s: float, name: str) -> None:
    while True:
        await asyncio.sleep(interval_s)
        try:
            await coro_fn()
        except Exception:
            log.exception("Periodic task %s failed", name)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
