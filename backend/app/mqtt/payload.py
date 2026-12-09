"""Parsing and validation of the ESP32 RTU MQTT payload.

Contract (esp32_rtu/telemetry.cpp + esp32_rtu.ino), published to <base>/data:

    {"mac": "A4:CF:12:34:56:78", "device": "A4CF12345678", "ip": "192.168.1.50",
     "name": "Freezer 1" (firmware 2026-12-09+; "" when not set),
     "location": "Server room 2", "time": "2026-12-06T16:30:00+08:00" | null,
     "simulated": true (only when simulating),
     "temperature": 24.31 | null, "humidity": 51.20 | null,
     "temperature_status": "OK"|"LOW"|"HIGH"|"SENSOR_ERROR", "humidity_status": ...,
     "limits": {"temperature": {"low": 10, "high": 35}, "humidity": {"low": 20, "high": 50}},
     "interval_s": 10, "record_interval_min": 5, "record": true, "rssi": -61, "uptime_s": 1234}
"""
from __future__ import annotations

import ipaddress
import json
import re
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

LimitStatus = Literal["OK", "LOW", "HIGH", "SENSOR_ERROR"]

UNASSIGNED_LOCATION = "Unassigned"
_MAC_RE = re.compile(r"^[0-9A-F]{12}$")


class Range(BaseModel):
    low: float | None = None
    high: float | None = None


class Limits(BaseModel):
    temperature: Range = Field(default_factory=Range)
    humidity: Range = Field(default_factory=Range)


class DevicePayload(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mac: str
    device: str | None = None
    ip: str | None = None
    name: str | None = None              # friendly sensor name; None when not set
    location: str = UNASSIGNED_LOCATION
    time: datetime | None = None
    simulated: bool = False
    temperature: float | None = None
    humidity: float | None = None
    temperature_status: LimitStatus = "SENSOR_ERROR"
    humidity_status: LimitStatus = "SENSOR_ERROR"
    limits: Limits = Field(default_factory=Limits)
    interval_s: int | None = None
    record_interval_min: int | None = None
    record: bool = False
    rssi: int | None = None
    uptime_s: int | None = None

    @field_validator("mac")
    @classmethod
    def _normalise_mac(cls, v: str) -> str:
        hexdigits = re.sub(r"[^0-9A-Fa-f]", "", v).upper()
        if not _MAC_RE.match(hexdigits):
            raise ValueError(f"invalid MAC address: {v!r}")
        return ":".join(hexdigits[i : i + 2] for i in range(0, 12, 2))

    @field_validator("name", mode="before")
    @classmethod
    def _clean_name(cls, v: object) -> str | None:
        """Sensor name from Program Settings (max 32 characters on the device).
        Empty or missing (older firmware) means no name: the portal shows the
        device ID instead."""
        s = str(v).strip() if v is not None else ""
        return s[:64] or None

    @field_validator("location", mode="before")
    @classmethod
    def _clean_location(cls, v: object) -> str:
        s = str(v).strip() if v is not None else ""
        return s[:64] or UNASSIGNED_LOCATION

    @field_validator("ip", mode="before")
    @classmethod
    def _valid_ip(cls, v: object) -> str | None:
        if not v:
            return None
        try:
            return str(ipaddress.ip_address(str(v)))
        except ValueError:
            return None

    @property
    def device_id(self) -> str:
        return self.device or self.mac.replace(":", "")


def parse_payload(raw: bytes | str, tz: ZoneInfo) -> DevicePayload:
    """Parse a <base>/data message. Raises ValueError on invalid input."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("payload is not a JSON object")
    p = DevicePayload.model_validate(data)
    if p.time is not None and p.time.tzinfo is None:
        # Device sends an explicit offset; a zone-less time means local (PHT)
        p.time = p.time.replace(tzinfo=tz)
    return p


def reading_timestamp(p: DevicePayload, received_at: datetime, max_skew_s: int) -> tuple[datetime, bool]:
    """Choose the canonical timestamp of a reading.

    Returns (ts, ts_from_device). The device time is used when the device clock
    is synced and plausible: recorded readings are taken exactly on the minute,
    so their device time lines up across sensors. Otherwise the server receive
    time is used.
    """
    if p.time is not None and abs((p.time - received_at).total_seconds()) <= max_skew_s:
        return p.time, True
    # Unsynced clock (time == null) or implausible skew: trust the server clock
    return received_at.replace(microsecond=(received_at.microsecond // 1000) * 1000), False


def is_stale(last_seen: datetime, interval_s: int | None, now: datetime, factor: float, floor_s: int) -> bool:
    limit = max((interval_s or 0) * factor, floor_s)
    return now - last_seen > timedelta(seconds=limit)
