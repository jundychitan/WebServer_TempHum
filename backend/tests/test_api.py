"""Integration tests for the history API against a real PostgreSQL.

Run with a throwaway database (it is wiped):
    TEST_DATABASE_URL=postgresql://temphum:temphum@localhost:5432/temphum_test pytest
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone

import asyncpg
import pytest

DSN = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DSN, reason="TEST_DATABASE_URL not set")

# Fixed "now", aligned to a 5-minute boundary, so counts are deterministic
NOW = datetime.now(timezone.utc).replace(second=0, microsecond=0)
NOW -= timedelta(minutes=NOW.minute % 5)

SEED = """
INSERT INTO locations (name) VALUES ('Server Room'), ('Warehouse');
INSERT INTO sensors (mac, device_id, location_id, temp_low, temp_high, hum_low, hum_high, record_interval_min)
VALUES ('A4:CF:00:00:00:01', 'A4CF00000001', 1, 18, 30, 40, 70, 5),
       ('A4:CF:00:00:00:02', 'A4CF00000002', 1, 18, 30, 40, 70, 5),
       ('A4:CF:00:00:00:03', 'A4CF00000003', 2, 18, 30, 40, 70, 5);  -- live-only: no readings
-- Sensor 1: every 5 min for 10 days (2880 rows), temperature 20..29
INSERT INTO readings (sensor_id, ts, location_id, temperature, humidity, temperature_status,
                      humidity_status, ts_from_device, received_at)
SELECT 1, ts, 1, 20.37 + (n % 10), 50.11, 'OK', 'OK', true, ts
FROM (SELECT ts, row_number() OVER (ORDER BY ts) AS n
      FROM generate_series($1::timestamptz - interval '10 days' + interval '5 min', $1, interval '5 min') ts) g;
-- One sensor error (NULL values) 1 h ago
UPDATE readings SET temperature = NULL, humidity = NULL,
       temperature_status = 'SENSOR_ERROR', humidity_status = 'SENSOR_ERROR'
WHERE sensor_id = 1 AND ts = $1 - interval '1 hour';
-- Sensor 2: simulated, last 24 h only (288 rows), temperature 35 (HIGH)
INSERT INTO readings (sensor_id, ts, location_id, temperature, humidity, temperature_status,
                      humidity_status, ts_from_device, received_at, simulated)
SELECT 2, ts, 1, 35, 60, 'HIGH', 'OK', true, ts, true
FROM generate_series($1::timestamptz - interval '24 hours' + interval '5 min', $1, interval '5 min') ts;
"""


async def _reset_and_seed(seed: bool):
    conn = await asyncpg.connect(DSN)
    try:
        if seed:
            # Multi-statement script: inline the fixed timestamp (test-only, trusted value)
            await conn.execute(SEED.replace("$1", f"'{NOW.isoformat()}'::timestamptz"))
        else:
            await conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
    finally:
        await conn.close()


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from app.config import settings
    from app.main import app

    settings.database_url = DSN
    settings.mqtt_enabled = False
    asyncio.run(_reset_and_seed(seed=False))
    with TestClient(app) as c:          # startup applies the migrations
        asyncio.run(_reset_and_seed(seed=True))
        yield c


def iso(dt):
    return dt.isoformat()


def test_locations_and_sensors(client):
    locs = client.get("/api/locations").json()
    assert [(l["name"], l["sensor_count"]) for l in locs] == [("Server Room", 2), ("Warehouse", 1)]
    sensors = client.get("/api/sensors", params={"location_id": 1}).json()
    assert [s["device_id"] for s in sensors] == ["A4CF00000001", "A4CF00000002"]
    s3 = client.get("/api/sensors/3").json()
    assert s3["location"] == "Warehouse" and s3["last_recorded"] is None
    assert s3["mac"] == "A4:CF:00:00:00:03"         # same format as the live view and devices
    assert client.get("/api/sensors/999").status_code == 404


def test_history_default_24h_raw(client):
    r = client.get("/api/sensors/1/history", params={"to": iso(NOW + timedelta(seconds=1))}).json()
    assert r["bucket_s"] is None
    assert len(r["t"]) == 288
    assert r["t"] == sorted(r["t"])
    assert r["limits"]["temperature"] == {"low": 18, "high": 30}
    # float4 storage must not leak artifacts like 20.3700008392334
    assert {round(v, 2) for v in r["temperature"] if v is not None} == {v for v in r["temperature"] if v is not None}
    assert 50.11 in r["humidity"]
    i = r["temperature_status"].index("SENSOR_ERROR")
    assert r["temperature"][i] is None and r["humidity"][i] is None


def test_history_long_range_is_bucketed(client):
    params = {"from": iso(NOW - timedelta(days=11)), "to": iso(NOW + timedelta(seconds=1))}
    r = client.get("/api/sensors/1/history", params=params).json()
    assert r["bucket_s"] == 900                    # 11 days / 1500 points -> 15 min
    assert sum(r["n"]) == 2880
    assert all(lo <= hi for lo, hi in zip(r["t_min"], r["t_max"]) if lo is not None)
    raw = client.get("/api/sensors/1/history", params={**params, "bucket": "raw"}).json()
    assert len(raw["t"]) == 2880


def test_history_live_only_sensor_is_empty(client):
    r = client.get("/api/sensors/3/history").json()
    assert r["t"] == [] and r["temperature"] == []


def test_naive_times_are_pht(client):
    local = NOW.astimezone(timezone(timedelta(hours=8))).replace(tzinfo=None)
    r = client.get("/api/sensors/1/history",
                   params={"from": (local - timedelta(minutes=30)).isoformat(),
                           "to": (local + timedelta(seconds=1)).isoformat()}).json()
    assert len(r["t"]) == 7                        # from <= ts < to: both 5-min endpoints included
    assert r["from"].endswith("+08:00")


def test_sparklines(client):
    r = client.get("/api/locations/1/sparklines").json()
    assert set(r["sensors"]) == {"1", "2"}
    assert all(len(s["t"]) <= 97 for s in r["sensors"].values())
    assert client.get("/api/locations/2/sparklines").json()["sensors"] == {}


def test_readings_table(client):
    base = {"from": iso(NOW - timedelta(hours=24)), "to": iso(NOW + timedelta(seconds=1))}
    r = client.get("/api/readings", params={**base, "page_size": 50}).json()
    # Sensor 1 also has a record exactly at the inclusive "from" bound; sensor 2 starts 5 min later
    assert r["total"] == 289 + 288 and r["pages"] == 12 and len(r["items"]) == 50
    assert r["items"][0]["ts"] <= r["items"][1]["ts"]
    assert r["items"][0]["ts"].endswith("+08:00")

    hot = client.get("/api/readings", params={**base, "sort": "temperature", "order": "desc"}).json()
    assert hot["items"][0]["temperature"] == 35 and hot["items"][0]["simulated"] is True

    # NULLs sort last in both directions
    cold = client.get("/api/readings", params={**base, "sort": "temperature", "order": "asc",
                                               "page": 6, "page_size": 100}).json()
    assert cold["items"][-1]["temperature"] is None

    real = client.get("/api/readings", params={**base, "include_simulated": "false"}).json()
    assert real["total"] == 289
    one = client.get("/api/readings", params=[*base.items(), ("sensor_id", 2), ("location_id", 1)]).json()
    assert one["total"] == 288 and {i["sensor_id"] for i in one["items"]} == {2}


@pytest.mark.parametrize("params", [
    {"from": "2026-12-07T10:00", "to": "2026-12-07T09:00"},       # from after to
    {"from": "yesterday", "to": "2026-12-07T09:00"},              # not ISO
    {"from": "2026-12-07T08:00", "to": "2026-12-07T09:00", "sort": "mac; DROP TABLE readings"},
    {"from": "2026-12-07T08:00", "to": "2026-12-07T09:00", "page_size": 5000},
])
def test_readings_validation(client, params):
    assert client.get("/api/readings", params=params).status_code == 422


# ---- Task 4: averaged rows, summary, comparison, Excel --------------------------
HOUR = NOW.replace(minute=0)
HOURLY = {"from": iso(HOUR - timedelta(hours=12)), "to": iso(HOUR)}   # 12 whole hours
DAY = {"from": iso(NOW - timedelta(hours=24)), "to": iso(NOW + timedelta(seconds=1))}


def test_readings_hourly_averages(client):
    r = client.get("/api/readings", params={**HOURLY, "interval": 3600, "page_size": 100}).json()
    assert r["interval"] == 3600 and r["total"] == 24          # 12 hours x 2 sensors
    assert all(i["readings"] == 12 for i in r["items"])
    assert sum(i["error_readings"] for i in r["items"]) == 1  # the sensor error 1 h ago
    s2 = [i for i in r["items"] if i["sensor_id"] == 2]
    assert all(i["temperature"] == 35 and i["alarm_readings"] == 12 for i in s2)
    s1 = [i for i in r["items"] if i["sensor_id"] == 1]
    assert all(i["temperature_min"] <= i["temperature"] <= i["temperature_max"] for i in s1)
    assert r["items"][0]["ts"].endswith(":00:00+08:00")

    hot = client.get("/api/readings", params={**HOURLY, "interval": 3600, "sort": "temperature",
                                              "order": "desc"}).json()
    assert hot["items"][0]["temperature"] == 35


@pytest.mark.parametrize("params", [
    {"interval": 7},                                   # not an offered interval
    {"interval": 3600, "sort": "temperature_status"},  # no status on averaged rows
])
def test_readings_interval_validation(client, params):
    assert client.get("/api/readings", params={**HOURLY, **params}).status_code == 422


def test_readings_summary(client):
    r = client.get("/api/readings/summary", params=DAY).json()
    assert r["readings"] == 289 + 288
    by_id = {i["sensor_id"]: i for i in r["items"]}
    assert set(by_id) == {1, 2}                         # live-only sensor 3 has no history
    s1, s2 = by_id[1], by_id[2]
    assert s1["readings"] == 289 and s1["error_count"] == 1
    assert s1["temperature_min"] == 20.37 and s1["temperature_max"] == 29.37
    assert s2["temperature_high_count"] == 288 and s2["simulated"] is True
    assert s1["first_ts"].endswith("+08:00")


def test_compare(client):
    r = client.get("/api/compare", params=[*DAY.items(), ("sensor_id", 1), ("sensor_id", 2)]).json()
    assert r["bucket_s"] == 300 and len(r["t"]) == 289
    s1, s2 = r["sensors"]
    assert s1["sensor_id"] == 1 and len(s1["temperature"]) == len(r["t"])
    assert s2["temperature"][0] is None and s2["temperature"][-1] == 35   # sensor 2 starts 5 min later
    assert client.get("/api/compare", params=DAY).status_code == 422
    many = [*DAY.items(), *[("sensor_id", i) for i in range(1, 10)]]
    assert client.get("/api/compare", params=many).status_code == 422


def _workbook(resp):
    import io

    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(resp.content), read_only=True)


def test_export_xlsx(client):
    import glob
    import tempfile

    r = client.get("/api/export.xlsx", params={**DAY, "sort": "temperature", "order": "desc"})
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert 'filename="temphum_' in r.headers["content-disposition"]
    wb = _workbook(r)
    assert wb.sheetnames == ["Summary", "Readings"]
    rows = list(wb["Readings"].iter_rows(values_only=True))
    assert rows[0][0] == "Time (PHT)" and len(rows) == 1 + 289 + 288
    assert isinstance(rows[1][0], datetime) and rows[1][4] == 35 and rows[1][5] == "High"
    assert rows[1][0].replace(tzinfo=None) == rows[1][0]    # wall-clock PHT, no tz
    summary = [row for row in wb["Summary"].iter_rows(values_only=True)]
    assert summary[0][0] == "Temperature & Humidity Report"
    assert any(row[0] == "Recorded readings" and row[1] == 577 for row in summary)
    assert not glob.glob(f"{tempfile.gettempdir()}/temphum-export-*")   # temp file removed

    hourly = _workbook(client.get("/api/export.xlsx", params={**HOURLY, "interval": 3600}))
    rows = list(hourly["Readings"].iter_rows(values_only=True))
    assert rows[0][0] == "Interval start (PHT)" and len(rows) == 1 + 24


def test_export_limits(client, monkeypatch):
    from app.api.export import export_lock
    from app.config import settings

    monkeypatch.setattr(settings, "export_max_rows", 100)
    r = client.get("/api/export.xlsx", params=DAY)
    assert r.status_code == 413 and "577" in r.json()["detail"]
    assert client.get("/api/export.xlsx", params={**HOURLY, "interval": 3600}).status_code == 200

    monkeypatch.setattr(export_lock, "locked", lambda: True)
    assert client.get("/api/export.xlsx", params=DAY).status_code == 429
