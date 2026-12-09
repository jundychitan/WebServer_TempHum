from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from app.mqtt.payload import UNASSIGNED_LOCATION, is_stale, parse_payload, reading_timestamp

PHT = ZoneInfo("Asia/Manila")

# Example payload from the esp32_rtu README
SAMPLE = b"""{
  "mac": "A4:CF:12:34:56:78", "device": "A4CF12345678", "ip": "192.168.1.50",
  "name": "Freezer 1", "location": "Server room 2", "time": "2026-12-06T16:30:00+08:00",
  "temperature": 24.31, "humidity": 51.20,
  "temperature_status": "OK", "humidity_status": "HIGH",
  "limits": {"temperature": {"low": 10, "high": 35}, "humidity": {"low": 20, "high": 50}},
  "interval_s": 10, "record_interval_min": 5, "record": true, "rssi": -61, "uptime_s": 1234
}"""


def test_parses_firmware_sample():
    p = parse_payload(SAMPLE, PHT)
    assert p.mac == "A4:CF:12:34:56:78"
    assert p.device_id == "A4CF12345678"
    assert p.name == "Freezer 1"
    assert p.location == "Server room 2"
    assert p.time == datetime(2026, 12, 6, 8, 30, tzinfo=timezone.utc)
    assert p.temperature == 24.31 and p.humidity == 51.2
    assert p.humidity_status == "HIGH"
    assert p.limits.humidity.high == 50
    assert p.record is True and p.simulated is False


def test_sensor_error_and_unsynced_clock():
    p = parse_payload(b'{"mac":"a4cf12345678","location":"  ","time":null,'
                      b'"temperature":null,"humidity":null,'
                      b'"temperature_status":"SENSOR_ERROR","humidity_status":"SENSOR_ERROR",'
                      b'"record":false,"simulated":true,"ip":null}', PHT)
    assert p.mac == "A4:CF:12:34:56:78"          # normalised
    assert p.location == UNASSIGNED_LOCATION
    assert p.name is None                         # older firmware: no "name" field
    assert p.time is None and p.temperature is None and p.ip is None
    assert p.simulated and not p.record


def test_naive_time_is_local():
    p = parse_payload(b'{"mac":"A4:CF:12:34:56:78","time":"2026-12-06T16:30:00"}', PHT)
    assert p.time.utcoffset() == timedelta(hours=8)


@pytest.mark.parametrize("raw", [b"not json", b"[1,2]", b'{"device":"x"}', b'{"mac":"zz"}',
                                 b'{"mac":"A4:CF:12:34:56:78","temperature_status":"WEIRD"}'])
def test_rejects_invalid(raw):
    with pytest.raises(ValueError):
        parse_payload(raw, PHT)


def test_timestamp_policy():
    p = parse_payload(SAMPLE, PHT)
    received = p.time + timedelta(seconds=2)
    assert reading_timestamp(p, received, 300) == (p.time, True)
    # Device clock far off: fall back to server time
    received = p.time + timedelta(hours=2)
    ts, from_device = reading_timestamp(p, received, 300)
    assert from_device is False and ts == received
    # Clock not synced
    p.time = None
    assert reading_timestamp(p, received, 300)[1] is False


def test_stale():
    now = datetime.now(timezone.utc)
    assert not is_stale(now - timedelta(seconds=25), 10, now, 3, 60)
    assert is_stale(now - timedelta(seconds=61), 10, now, 3, 60)
    assert not is_stale(now - timedelta(seconds=250), 100, now, 3, 60)


@pytest.mark.parametrize("raw_name, expected", [('""', None), ('"   "', None), ("null", None),
                                                 ('"  Freezer 1 "', "Freezer 1")])
def test_sensor_name(raw_name, expected):
    p = parse_payload(f'{{"mac":"A4:CF:12:34:56:78","name":{raw_name}}}'.encode(), PHT)
    assert p.name == expected
