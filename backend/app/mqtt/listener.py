"""MQTT listener: subscribes to the device topics and dispatches messages.

<base>/data    JSON reading -> live state (always) + database (record == true)
<base>/status  "online"/"offline" (retained; "offline" is the device's Last Will)

It also broadcasts the server time on server_data/timeSync, which the devices
need to set their clocks (and so to send "time" and take minute-aligned records).
"""
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone

import aiomqtt

from app.config import Settings
from app.mqtt.payload import parse_payload, reading_timestamp
from app.services.ingest import RecordWriter, SensorRegistry
from app.services.live import LiveState

log = logging.getLogger(__name__)


class MqttListener:
    def __init__(self, settings: Settings, registry: SensorRegistry, writer: RecordWriter, live: LiveState):
        self.s = settings
        self.registry = registry
        self.writer = writer
        self.live = live
        self.connected = False
        self.messages = 0
        self.invalid = 0
        self._pending_status: dict[str, str] = {}   # base topic -> status, until its MAC is known

    # ---- connection loop -----------------------------------------------------
    async def run(self) -> None:
        backoff = 1.0
        while True:
            try:
                async with aiomqtt.Client(
                    hostname=self.s.mqtt_host,
                    port=self.s.mqtt_port,
                    username=self.s.mqtt_username,
                    password=self.s.mqtt_password,
                    identifier=self.s.mqtt_client_id,
                    keepalive=30,
                ) as client:
                    for topic in self.s.topic_list:
                        await client.subscribe(topic)
                    self.connected = True
                    backoff = 1.0
                    log.info("MQTT connected to %s:%d, subscribed to %s",
                             self.s.mqtt_host, self.s.mqtt_port, self.s.topic_list)
                    timesync = asyncio.create_task(self._timesync_loop(client))
                    try:
                        async for msg in client.messages:
                            await self._dispatch(str(msg.topic), msg.payload)
                    finally:
                        timesync.cancel()
            except aiomqtt.MqttError as e:
                log.warning("MQTT connection lost/failed: %s; reconnecting in %.0fs", e, backoff)
            finally:
                self.connected = False
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 30)

    async def _timesync_loop(self, client: aiomqtt.Client) -> None:
        while True:
            now = datetime.now(self.s.tz).replace(microsecond=0)
            # Explicit offset, e.g. {"time": "2026-12-07T16:30:00+08:00"}; not retained,
            # so a device that connects later never syncs to a stale time.
            await client.publish(self.s.timesync_topic, json.dumps({"time": now.isoformat()}))
            await asyncio.sleep(self.s.timesync_interval_s)

    # ---- message handling ------------------------------------------------------
    async def _dispatch(self, topic: str, payload: bytes | bytearray) -> None:
        self.messages += 1
        try:
            base, _, kind = topic.rpartition("/")
            if kind == "data":
                await self.handle_data(base, bytes(payload))
            elif kind == "status":
                await self.handle_status(base, bytes(payload).decode("utf-8", "replace").strip().lower())
        except Exception:
            self.invalid += 1
            log.exception("Failed to handle message on %s: %.200r", topic, payload)

    async def handle_data(self, base: str, raw: bytes) -> None:
        received_at = datetime.now(timezone.utc)
        try:
            p = parse_payload(raw, self.s.tz)
        except ValueError as e:   # includes JSON and pydantic validation errors
            self.invalid += 1
            log.warning("Invalid payload on %s/data: %s", base, e)
            return

        # 1) Database registration (sensor row). Failure must not block live display.
        sensor_id: int | None
        try:
            sensor_id = await self.registry.ensure(p, base, received_at)
        except Exception:
            log.exception("Could not register sensor %s", p.mac)
            sensor_id = self.registry.cached_id(p.mac)

        # 2) Live display: every reading
        self.live.update_reading(p, sensor_id, received_at, self.registry.location_id_cached(p.location))

        # A retained status may have arrived before we knew this topic's MAC
        if base in self._pending_status:
            await self.handle_status(base, self._pending_status.pop(base))

        # 3) Persistence: only record == true
        if not p.record:
            return
        if p.simulated and not self.s.store_simulated:
            return
        if sensor_id is None:
            log.error("Recorded reading from %s lost: sensor not registered", p.mac)
            return
        ts, from_device = reading_timestamp(p, received_at, self.s.max_device_clock_skew_s)
        self.writer.submit((
            sensor_id, ts, self.registry.location_id_cached(p.location),
            p.temperature, p.humidity, p.temperature_status, p.humidity_status,
            from_device, received_at, p.rssi, p.simulated,
        ))

    async def handle_status(self, base: str, status: str) -> None:
        if status not in ("online", "offline"):
            log.warning("Unknown status %r on %s/status", status, base)
            return
        mac = self.registry.base_to_mac.get(base)
        if mac is None:
            self._pending_status[base] = status
            return
        self.live.update_connection(mac, status)
        await self.registry.set_connection(mac, status, datetime.now(timezone.utc))
