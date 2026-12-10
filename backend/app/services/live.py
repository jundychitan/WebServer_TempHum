"""In-memory latest state of every sensor and fan-out to WebSocket clients.

Every message (record true or false) updates this state, so the dashboard is
live regardless of persistence. Nothing here touches the database.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from app.config import Settings
from app.mqtt.payload import DevicePayload, is_stale

log = logging.getLogger(__name__)


class LiveState:
    def __init__(self, settings: Settings) -> None:
        self._s = settings
        self._sensors: dict[str, dict[str, Any]] = {}   # mac -> snapshot
        self._clients: set[asyncio.Queue] = set()
        self._hidden: set[str] = set()                    # macs of disabled sensors
        self._loc_names: dict[int, str] = {}              # location_id -> name shown

    # ---- portal settings ---------------------------------------------------
    def load_settings(self, hidden_macs: list[str], location_names: dict[int, str]) -> None:
        self._hidden = {m.upper() for m in hidden_macs}
        self._loc_names = dict(location_names)

    def set_hidden(self, mac: str, hidden: bool) -> None:
        """Hide or show a sensor; clients get a fresh snapshot."""
        mac = mac.upper()
        (self._hidden.add if hidden else self._hidden.discard)(mac)
        self._broadcast({"type": "snapshot", "groups": self.grouped()})

    def set_location_name(self, location_id: int, name: str) -> None:
        self._loc_names[location_id] = name
        for snap in self._sensors.values():
            if snap.get("location_id") == location_id:
                snap["location"] = name
        self._broadcast({"type": "snapshot", "groups": self.grouped()})

    # ---- updates -----------------------------------------------------------
    def seed(self, rows: list[Any]) -> None:
        """Load known sensors from the database at startup, so sensors that are
        offline still appear (as stale, with their last location)."""
        for r in rows:
            mac = r["mac"].upper()
            self._sensors[mac] = {
                "mac": mac, "sensor_id": r["id"], "device_id": r["device_id"], "name": r["name"],
                "location": r["location"], "location_id": r["location_id"], "ip": r["ip"], "interval_s": r["read_interval_s"],
                "record_interval_min": r["record_interval_min"], "simulated": r["simulated"],
                "connection": r["connection_status"],
                "received_at": r["last_seen"].isoformat(),
                "limits": {"temperature": {"low": r["temp_low"], "high": r["temp_high"]},
                           "humidity": {"low": r["hum_low"], "high": r["hum_high"]}},
                "temperature": None, "humidity": None,
                "temperature_status": None, "humidity_status": None,
            }

    def update_reading(self, p: DevicePayload, sensor_id: int | None, received_at: datetime,
                       location_id: int | None = None) -> dict[str, Any]:
        snap = self._sensors.setdefault(p.mac, {"mac": p.mac, "connection": None})
        snap.update(
            sensor_id=sensor_id,
            device_id=p.device_id,
            name=p.name,
            location=self._loc_names.get(location_id, p.location) if location_id is not None else p.location,
            location_id=location_id,
            ip=p.ip,
            time=p.time.isoformat() if p.time else None,
            received_at=received_at.isoformat(),
            temperature=p.temperature,
            humidity=p.humidity,
            temperature_status=p.temperature_status,
            humidity_status=p.humidity_status,
            limits=p.limits.model_dump(),
            interval_s=p.interval_s,
            record_interval_min=p.record_interval_min,
            record=p.record,
            rssi=p.rssi,
            uptime_s=p.uptime_s,
            simulated=p.simulated,
        )
        # A data message proves the device is connected, whatever the retained status says
        snap["connection"] = "online"
        if p.mac not in self._hidden:
            self._broadcast({"type": "reading", "sensor": self._view(snap)})
        return snap

    def update_connection(self, mac: str, status: str) -> None:
        snap = self._sensors.setdefault(mac, {"mac": mac})
        snap["connection"] = status
        if mac not in self._hidden:
            self._broadcast({"type": "status", "mac": mac, "connection": status})

    # ---- queries -----------------------------------------------------------
    def _view(self, snap: dict[str, Any]) -> dict[str, Any]:
        out = dict(snap)
        rec = snap.get("received_at")
        out["stale"] = (
            rec is None
            or is_stale(datetime.fromisoformat(rec), snap.get("interval_s"),
                        datetime.now(timezone.utc), self._s.stale_factor, self._s.stale_floor_s)
        )
        return out

    def snapshot(self) -> list[dict[str, Any]]:
        return [self._view(s) for m, s in self._sensors.items() if m not in self._hidden]

    def grouped(self) -> list[dict[str, Any]]:
        """Sensors grouped by location, both sorted by name."""
        groups: dict[str, list[dict[str, Any]]] = {}
        for s in self.snapshot():
            groups.setdefault(s.get("location") or "Unassigned", []).append(s)
        return [
            {"location": loc, "sensors": sorted(items, key=lambda x: x.get("device_id") or x["mac"])}
            for loc, items in sorted(groups.items(), key=lambda kv: kv[0].lower())
        ]

    # ---- WebSocket fan-out -------------------------------------------------
    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=1000)
        self._clients.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._clients.discard(q)

    def _broadcast(self, msg: dict[str, Any]) -> None:
        for q in list(self._clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                # Slow client: drop it. The None sentinel tells its WebSocket
                # handler to close; the browser reconnects and gets a fresh snapshot.
                log.warning("Dropping slow WebSocket client")
                self._clients.discard(q)
                while not q.empty():
                    q.get_nowait()
                q.put_nowait(None)
