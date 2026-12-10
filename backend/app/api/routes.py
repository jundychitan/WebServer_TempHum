"""REST endpoints for sensors, locations and historical data.

Times in query parameters are ISO 8601. A time without an offset is read as
local time (PHT), like the devices do: from=2026-12-07T08:00 means 08:00 PHT.
Series timestamps are returned as Unix seconds (what uPlot uses); table rows
carry ISO times in PHT.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from app.api.export import ExportRequest, build_workbook, export_filename, export_lock
from app.api.queries import (
    BUCKET_SORT_COLUMNS, EXPORT_INTERVALS, SERIES_BUCKET_SQL, SERIES_RAW_SQL, SORT_COLUMNS,
    SPARKLINES_SQL, RangeFilter, bucketed_count_query, bucketed_readings_query, choose_bucket,
    compare_series_query, readings_count_query, readings_query, summary_query,
)
from app.auth import require
from app.config import settings
from app.permissions import EXPORT, VIEW

# Every role may view; the sign-in itself is checked by AuthMiddleware
router = APIRouter(prefix="/api", dependencies=[Depends(require(VIEW))])

MAX_PAGE_SIZE = 1000

SENSOR_SQL = """
    SELECT s.id, upper(s.mac::text) AS mac, s.device_id, s.name,
           coalesce(s.name, s.device_id) AS display_name,
           s.location_id, coalesce(l.display_name, l.name, 'Unassigned') AS location,
           host(s.ip) AS ip, s.temp_low, s.temp_high, s.hum_low, s.hum_high,
           s.read_interval_s, s.record_interval_min, s.simulated, s.enabled,
           s.connection_status, s.status_changed_at, s.first_seen, s.last_seen,
           (SELECT max(ts) FROM readings r WHERE r.sensor_id = s.id) AS last_recorded
    FROM sensors s LEFT JOIN locations l ON l.id = s.location_id
"""


def _parse_time(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        raise HTTPException(422, f"{name}: invalid date/time {value!r}, use ISO 8601 e.g. 2026-12-07T08:00")
    return dt.replace(tzinfo=settings.tz) if dt.tzinfo is None else dt


def _range(frm: str | None, to: str | None, default_hours: float = 24) -> tuple[datetime, datetime]:
    end = _parse_time(to, "to") or datetime.now(timezone.utc)
    start = _parse_time(frm, "from") or end - timedelta(hours=default_hours)
    if start >= end:
        raise HTTPException(422, "'from' must be before 'to'")
    return start, end


def _iso_local(dt: datetime) -> str:
    return dt.astimezone(settings.tz).isoformat()


def _round(o):
    """Round floats to 2 decimals. Values are stored as float4 ("real"), so 31.88
    reads back as 31.8799991607666; the devices send 2 decimals."""
    if isinstance(o, float):
        return round(o, 2)
    if isinstance(o, list):
        return [_round(v) for v in o]
    if isinstance(o, dict):
        return {k: _round(v) for k, v in o.items()}
    return o


def _pool(request: Request):
    return request.app.state.pool


# ---- sensors & locations -----------------------------------------------------
@router.get("/locations")
async def list_locations(request: Request):
    rows = await _pool(request).fetch("""
        SELECT l.id, l.name, coalesce(l.display_name, l.name) AS display_name, l.sort_order,
               count(s.id) FILTER (WHERE s.enabled) AS sensor_count
        FROM locations l LEFT JOIN sensors s ON s.location_id = l.id
        GROUP BY l.id ORDER BY l.sort_order, lower(coalesce(l.display_name, l.name))
    """)
    return [dict(r) for r in rows]


@router.get("/sensors")
async def list_sensors(request: Request, location_id: int | None = None, include_disabled: bool = False):
    where, args = [], []
    if not include_disabled:
        where.append("s.enabled")
    if location_id is not None:
        args.append(location_id)
        where.append(f"s.location_id = ${len(args)}")
    sql = SENSOR_SQL + (" WHERE " + " AND ".join(where) if where else "") + \
        " ORDER BY lower(coalesce(l.display_name, l.name, 'Unassigned')), display_name"
    return _round([dict(r) for r in await _pool(request).fetch(sql, *args)])


@router.get("/sensors/{sensor_id}")
async def get_sensor(request: Request, sensor_id: int):
    row = await _pool(request).fetchrow(SENSOR_SQL + " WHERE s.id = $1", sensor_id)
    if row is None:
        raise HTTPException(404, "sensor not found")
    return _round(dict(row))


# ---- graphs --------------------------------------------------------------------
@router.get("/sensors/{sensor_id}/history")
async def sensor_history(
    request: Request, sensor_id: int,
    frm: Annotated[str | None, Query(alias="from")] = None,
    to: str | None = None,
    bucket: Annotated[str, Query(pattern=r"^(auto|raw|\d+)$")] = "auto",
):
    """Temperature and humidity series for one sensor (default: last 24 h).

    bucket=auto returns raw recorded readings for short ranges and averaged
    buckets (with min/max) for long ones; bucket=raw forces raw readings
    (max 50,000); bucket=<seconds> forces a bucket size (min 60).
    """
    pool = _pool(request)
    sensor = await pool.fetchrow(
        "SELECT id, record_interval_min, temp_low, temp_high, hum_low, hum_high FROM sensors WHERE id = $1",
        sensor_id)
    if sensor is None:
        raise HTTPException(404, "sensor not found")
    start, end = _range(frm, to)

    if bucket == "raw":
        bucket_s = None
    elif bucket == "auto":
        bucket_s = choose_bucket(start, end, (sensor["record_interval_min"] or 5) * 60)
    else:
        bucket_s = max(int(bucket), 60)

    out = {
        "sensor_id": sensor_id,
        "from": _iso_local(start), "to": _iso_local(end),
        "bucket_s": bucket_s,
        "limits": {"temperature": {"low": sensor["temp_low"], "high": sensor["temp_high"]},
                   "humidity": {"low": sensor["hum_low"], "high": sensor["hum_high"]}},
    }
    if bucket_s is None:
        rows = await pool.fetch(SERIES_RAW_SQL + " LIMIT 50001", sensor_id, start, end)
        if len(rows) > 50000:
            raise HTTPException(422, "too many points for bucket=raw; use a shorter range or bucket=auto")
        out.update(
            t=[r["t"] for r in rows],
            temperature=[r["temperature"] for r in rows],
            humidity=[r["humidity"] for r in rows],
            temperature_status=[r["ts_status"] for r in rows],
            humidity_status=[r["h_status"] for r in rows],
        )
    else:
        rows = await pool.fetch(SERIES_BUCKET_SQL, sensor_id, start, end, bucket_s)
        out.update({k: [r[k] for r in rows] for k in
                    ("t", "temperature", "t_min", "t_max", "humidity", "h_min", "h_max", "n")})
    return _round(out)


@router.get("/locations/{location_id}/sparklines")
async def location_sparklines(
    request: Request, location_id: int,
    hours: Annotated[float, Query(gt=0, le=168)] = 24,
    bucket_min: Annotated[int, Query(ge=1, le=240)] = 15,
):
    """Downsampled series for every sensor in a location, for the dashboard cards.
    Sensors with no recorded readings (live-only) are absent from "sensors"."""
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    rows = await _pool(request).fetch(SPARKLINES_SQL, location_id, since, bucket_min * 60)
    series: dict[int, dict[str, list]] = {}
    for r in rows:
        s = series.setdefault(r["sensor_id"], {"t": [], "temperature": [], "humidity": []})
        s["t"].append(r["t"])
        s["temperature"].append(r["temperature"])
        s["humidity"].append(r["humidity"])
    return _round({"location_id": location_id, "hours": hours, "bucket_s": bucket_min * 60, "sensors": series})


# ---- range extraction: table, summary, comparison graphs, Excel ---------------
MAX_COMPARE_SENSORS = 8      # one line colour per sensor; more is unreadable
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
SortColumn = Literal[tuple(SORT_COLUMNS)]  # type: ignore[valid-type]


def range_filter(
    frm: Annotated[str, Query(alias="from")],
    to: str,
    location_id: Annotated[list[int], Query()] = [],
    sensor_id: Annotated[list[int], Query()] = [],
    include_simulated: bool = True,
) -> RangeFilter:
    """Shared filters: a date/time range, optional locations and sensors (both
    must match when both are given), and whether to include simulated data."""
    start, end = _range(frm, to)
    return RangeFilter(start, end, location_id, sensor_id, include_simulated)


Filter = Annotated[RangeFilter, Depends(range_filter)]


def _interval(interval: int | None, sort: str) -> int | None:
    """Validate the averaging interval (seconds; None = every reading)."""
    if interval is None or interval == 0:
        return None
    if interval not in EXPORT_INTERVALS:
        raise HTTPException(422, f"interval must be one of {', '.join(map(str, EXPORT_INTERVALS))} seconds")
    if sort not in BUCKET_SORT_COLUMNS:
        raise HTTPException(422, f"averaged rows cannot be sorted by {sort}")
    return interval


async def _row_count(pool, f: RangeFilter, bucket_s: int | None) -> int:
    if bucket_s is None:
        sql, args = readings_count_query(f)
    else:
        sql, args = bucketed_count_query(f, bucket_s)
    return await pool.fetchval(sql, *args)


@router.get("/readings")
async def readings(
    request: Request, f: Filter,
    interval: int | None = None,
    sort: SortColumn = "ts",
    order: Literal["asc", "desc"] = "asc",
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 100,
):
    """Recorded readings in a date/time range, sortable and paged, for the
    extraction table. With interval=<seconds> (300, 900, 1800, 3600, 10800,
    21600, 43200 or 86400) rows are averages per sensor and interval, with
    min/max and counts; status columns are then not available for sorting."""
    bucket_s = _interval(interval, sort)
    pool = _pool(request)
    total = await _row_count(pool, f, bucket_s)
    if bucket_s is None:
        sql, args = readings_query(f, sort, order == "desc", page_size, (page - 1) * page_size)
    else:
        sql, args = bucketed_readings_query(f, bucket_s, sort, order == "desc", page_size, (page - 1) * page_size)
    items = []
    for r in await pool.fetch(sql, *args):
        d = dict(r)
        d["ts"] = _iso_local(d["ts"])
        items.append(d)
    return {
        "from": _iso_local(f.start), "to": _iso_local(f.end), "interval": bucket_s,
        "total": total, "page": page, "page_size": page_size,
        "pages": -(-total // page_size), "sort": sort, "order": order,
        "export_max_rows": settings.export_max_rows,
        "items": _round(items),
    }


@router.get("/readings/summary")
async def readings_summary(request: Request, f: Filter):
    """Per-sensor statistics over the range: count, first/last reading,
    min/avg/max, readings below/above limits and sensor errors."""
    sql, args = summary_query(f)
    rows = await _pool(request).fetch(sql, *args)
    items = []
    for r in rows:
        d = dict(r)
        d["first_ts"], d["last_ts"] = _iso_local(d["first_ts"]), _iso_local(d["last_ts"])
        items.append(d)
    return {"from": _iso_local(f.start), "to": _iso_local(f.end),
            "readings": sum(d["readings"] for d in items), "items": _round(items)}


@router.get("/compare")
async def compare(request: Request, f: Filter):
    """Temperature and humidity of up to 8 sensors on one shared time grid
    (averages per bucket; the bucket grows with the range), for overlay graphs."""
    if not f.sensor_ids:
        raise HTTPException(422, "choose at least one sensor_id")
    if len(f.sensor_ids) > MAX_COMPARE_SENSORS:
        raise HTTPException(422, f"compare at most {MAX_COMPARE_SENSORS} sensors")
    pool = _pool(request)
    rec_min = await pool.fetchval(
        "SELECT min(record_interval_min) FROM sensors WHERE id = ANY($1::int[])", f.sensor_ids) or 5
    rec_s = max(rec_min * 60, 60)
    bucket_s = choose_bucket(f.start, f.end, rec_s) or rec_s
    sql, args = compare_series_query(f, bucket_s)
    rows = await pool.fetch(sql, *args)
    t = sorted({r["t"] for r in rows})
    idx = {v: i for i, v in enumerate(t)}
    series = {sid: {"temperature": [None] * len(t), "humidity": [None] * len(t)} for sid in f.sensor_ids}
    for r in rows:
        s = series[r["sensor_id"]]
        s["temperature"][idx[r["t"]]] = r["temperature"]
        s["humidity"][idx[r["t"]]] = r["humidity"]
    return _round({
        "from": _iso_local(f.start), "to": _iso_local(f.end), "bucket_s": bucket_s, "t": t,
        "sensors": [{"sensor_id": sid, **series[sid]} for sid in f.sensor_ids],
    })


@router.get("/export.xlsx", response_class=FileResponse, dependencies=[Depends(require(EXPORT))])
async def export_xlsx(
    request: Request, f: Filter,
    interval: int | None = None,
    sort: SortColumn = "ts",
    order: Literal["asc", "desc"] = "asc",
):
    """The same rows as /api/readings (all pages, same sort) as an Excel file,
    with a Summary sheet. One export runs at a time (HTTP 429 otherwise); more
    than EXPORT_MAX_ROWS rows is refused with HTTP 413."""
    bucket_s = _interval(interval, sort)
    if export_lock.locked():
        raise HTTPException(429, "Another export is being prepared. Try again in a moment.")
    async with export_lock:
        pool = _pool(request)
        total = await _row_count(pool, f, None)
        n_rows = total if bucket_s is None else await _row_count(pool, f, bucket_s)
        if n_rows > settings.export_max_rows:
            raise HTTPException(413, (
                f"This export would have {n_rows:,} rows; the limit is {settings.export_max_rows:,} "
                "(Excel holds about 1 million rows per sheet). Choose a shorter range, fewer sensors "
                "or an averaging interval."))
        loc_names = [r[0] for r in await pool.fetch(
            "SELECT coalesce(display_name, name) FROM locations WHERE id = ANY($1::smallint[]) ORDER BY 1",
            f.location_ids)] if f.location_ids else None
        sensor_names = [r[0] for r in await pool.fetch(
            "SELECT coalesce(name, device_id) FROM sensors WHERE id = ANY($1::int[]) ORDER BY 1",
            f.sensor_ids)] if f.sensor_ids else None
        req = ExportRequest(f, bucket_s, sort, order == "desc", loc_names, sensor_names)
        path = await build_workbook(pool, req, total)
    return FileResponse(path, media_type=XLSX_TYPE, filename=export_filename(req),
                        background=BackgroundTask(os.unlink, path))
