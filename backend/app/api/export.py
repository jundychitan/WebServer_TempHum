"""Excel (.xlsx) export of recorded readings.

The workbook has two sheets:
  Summary   report parameters and per-sensor statistics for the range
  Readings  every recorded reading, or averages per interval

XlsxWriter's constant-memory mode streams rows to disk, so memory stays flat
however many rows are exported (benchmarked about twice as fast as openpyxl's
write-only mode). Rows come from a server-side cursor in chunks, and each chunk
is written in a worker thread: the event loop (MQTT listener, live feed, API)
keeps running while a large export is built.
"""
from __future__ import annotations

import asyncio
import os
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone

import xlsxwriter

from app.api.queries import (
    RangeFilter, bucketed_readings_query, readings_query, summary_query,
)
from app.config import settings

CHUNK = 5000
# Only one export runs at a time; a second request gets HTTP 429
export_lock = asyncio.Lock()

STATUS_TEXT = {"OK": "OK", "LOW": "Low", "HIGH": "High", "SENSOR_ERROR": "Sensor error"}

# Column formats, by key (created once per workbook in _Formats)
DATE, NUM, INT = "date", "num", "int"

@dataclass
class ExportRequest:
    filter: RangeFilter
    bucket_s: int | None          # None = every reading
    sort: str = "ts"
    desc: bool = False
    location_names: list[str] | None = None
    sensor_names: list[str] | None = None


INTERVAL_LABELS = {
    300: "5-minute averages", 900: "15-minute averages", 1800: "30-minute averages",
    3600: "Hourly averages", 3 * 3600: "3-hour averages", 6 * 3600: "6-hour averages",
    12 * 3600: "12-hour averages", 86400: "Daily averages",
}


def interval_label(bucket_s: int | None) -> str:
    if bucket_s is None:
        return "All recorded readings"
    return INTERVAL_LABELS.get(bucket_s, f"{bucket_s // 60}-minute averages")


def _local(dt: datetime | None) -> datetime | None:
    """Excel has no time zones: write wall-clock PHT."""
    return dt.astimezone(settings.tz).replace(tzinfo=None) if dt is not None else None


def _num(v):
    return round(v, 2) if v is not None else None


def _limits(lo, hi) -> str:
    def f(v):
        return f"{v:g}" if v is not None else "–"
    return f"{f(lo)} to {f(hi)}"


class _Formats:
    def __init__(self, wb: xlsxwriter.Workbook):
        self.by_key = {
            DATE: wb.add_format({"num_format": "yyyy-mm-dd hh:mm:ss", "align": "left"}),
            NUM: wb.add_format({"num_format": "0.00"}),
            INT: wb.add_format({"num_format": "0"}),
            None: None,
        }
        self.header = wb.add_format({"bold": True, "bg_color": "#E8E8E8", "text_wrap": True,
                                     "valign": "top", "bottom": 1})
        self.label = wb.add_format({"bold": True})
        self.title = wb.add_format({"bold": True, "font_size": 14})


class _Sheet:
    """A sheet written strictly row by row (required by constant-memory mode)."""

    def __init__(self, wb: xlsxwriter.Workbook, fmt: _Formats, title: str):
        self.ws = wb.add_worksheet(title)
        self.fmt = fmt
        self.formats: list = []
        self.rows = 0

    def columns(self, spec: list[tuple[str, float, str | None]]):
        for i, (_, width, _) in enumerate(spec):
            self.ws.set_column(i, i, width)
        self.formats = [self.fmt.by_key[key] for _, _, key in spec]

    def header(self, names: list[str]):
        self.ws.set_row(self.rows, 30)
        self.ws.write_row(self.rows, 0, names, self.fmt.header)
        self.rows += 1

    def row(self, values: list):
        write, r = self.ws.write, self.rows
        for col, (v, f) in enumerate(zip(values, self.formats)):
            if v is not None:
                write(r, col, v, f)
        self.rows += 1

    def pair(self, label: str, value, key: str | None = None):
        self.ws.write(self.rows, 0, label, self.fmt.label)
        if value is not None:
            self.ws.write(self.rows, 1, value, self.fmt.by_key[key])
        self.rows += 1


RAW_COLUMNS = [
    ("Time (PHT)", 20, DATE), ("Location", 18, None), ("Sensor", 16, None), ("MAC", 19, None),
    ("Temperature (°C)", 13, NUM), ("Temperature status", 13, None),
    ("Humidity (%RH)", 13, NUM), ("Humidity status", 13, None),
    ("Time source", 11, None), ("Simulated", 10, None),
]
BUCKET_COLUMNS = [
    ("Interval start (PHT)", 20, DATE), ("Location", 18, None), ("Sensor", 16, None), ("MAC", 19, None),
    ("Readings", 9, INT),
    ("Temperature avg (°C)", 13, NUM), ("Temperature min (°C)", 13, NUM), ("Temperature max (°C)", 13, NUM),
    ("Humidity avg (%RH)", 13, NUM), ("Humidity min (%RH)", 13, NUM), ("Humidity max (%RH)", 13, NUM),
    ("Readings outside limits", 12, INT), ("Sensor errors", 9, INT), ("Simulated", 10, None),
]
SUMMARY_COLUMNS = [
    ("Location", 18, None), ("Sensor", 16, None), ("MAC", 19, None), ("Readings", 9, INT),
    ("First reading (PHT)", 20, DATE), ("Last reading (PHT)", 20, DATE),
    ("Temperature min (°C)", 13, NUM), ("Temperature avg (°C)", 13, NUM),
    ("Temperature max (°C)", 13, NUM), ("Temperature limits (°C)", 13, None),
    ("Temperature low readings", 12, INT), ("Temperature high readings", 12, INT),
    ("Humidity min (%RH)", 13, NUM), ("Humidity avg (%RH)", 13, NUM),
    ("Humidity max (%RH)", 13, NUM), ("Humidity limits (%RH)", 13, None),
    ("Humidity low readings", 12, INT), ("Humidity high readings", 12, INT),
    ("Sensor errors", 9, INT), ("Simulated", 10, None),
]


def _raw_values(r) -> list:
    return [
        _local(r["ts"]), r["location"], r["sensor_name"], r["mac"],
        _num(r["temperature"]), STATUS_TEXT.get(r["temperature_status"], r["temperature_status"]),
        _num(r["humidity"]), STATUS_TEXT.get(r["humidity_status"], r["humidity_status"]),
        "Device" if r["ts_from_device"] else "Server", "Yes" if r["simulated"] else "No",
    ]


def _bucket_values(r) -> list:
    return [
        _local(r["ts"]), r["location"], r["sensor_name"], r["mac"], r["readings"],
        _num(r["temperature"]), _num(r["temperature_min"]), _num(r["temperature_max"]),
        _num(r["humidity"]), _num(r["humidity_min"]), _num(r["humidity_max"]),
        r["alarm_readings"], r["error_readings"], "Yes" if r["simulated"] else "No",
    ]


def _write_summary(wb: xlsxwriter.Workbook, fmt: _Formats, req: ExportRequest, summary: list, total: int):
    f = req.filter
    sh = _Sheet(wb, fmt, "Summary")
    sh.columns(SUMMARY_COLUMNS)
    sh.ws.write(0, 0, "Temperature & Humidity Report", fmt.title)
    sh.rows = 2
    sh.pair("From (PHT)", _local(f.start), DATE)
    sh.pair("To (PHT)", _local(f.end), DATE)
    sh.pair("Readings sheet", interval_label(req.bucket_s))
    sh.pair("Locations", ", ".join(req.location_names) if req.location_names else "All")
    sh.pair("Sensors", ", ".join(req.sensor_names) if req.sensor_names else "All")
    sh.pair("Simulated data", "Included" if f.include_simulated else "Excluded")
    sh.pair("Recorded readings", total, INT)
    sh.pair("Generated (PHT)", _local(datetime.now(timezone.utc).replace(microsecond=0)), DATE)
    sh.rows += 1
    header_row = sh.rows
    sh.header([name for name, _, _ in SUMMARY_COLUMNS])
    for r in summary:
        sh.row([
            r["location"], r["sensor_name"], r["mac"], r["readings"],
            _local(r["first_ts"]), _local(r["last_ts"]),
            _num(r["temperature_min"]), _num(r["temperature_avg"]), _num(r["temperature_max"]),
            _limits(r["temp_low"], r["temp_high"]),
            r["temperature_low_count"], r["temperature_high_count"],
            _num(r["humidity_min"]), _num(r["humidity_avg"]), _num(r["humidity_max"]),
            _limits(r["hum_low"], r["hum_high"]),
            r["humidity_low_count"], r["humidity_high_count"],
            r["error_count"], "Yes" if r["simulated"] else "No",
        ])
    if summary:
        sh.ws.freeze_panes(header_row + 1, 2)
        sh.ws.autofilter(header_row, 0, sh.rows - 1, len(SUMMARY_COLUMNS) - 1)
    else:
        sh.ws.write(sh.rows, 0, "No recorded readings match this range and these filters.")


async def build_workbook(pool, req: ExportRequest, total: int) -> str:
    """Write the workbook to a temporary file and return its path (caller deletes it)."""
    f = req.filter
    sql, args = summary_query(f)
    summary = await pool.fetch(sql, *args)

    fd, path = tempfile.mkstemp(prefix="temphum-export-", suffix=".xlsx")
    os.close(fd)
    try:
        wb = xlsxwriter.Workbook(path, {"constant_memory": True, "in_memory": False})
        fmt = _Formats(wb)
        _write_summary(wb, fmt, req, summary, total)

        if req.bucket_s is None:
            spec, to_values = RAW_COLUMNS, _raw_values
            sql, args = readings_query(f, req.sort, req.desc)
        else:
            spec, to_values = BUCKET_COLUMNS, _bucket_values
            sql, args = bucketed_readings_query(f, req.bucket_s, req.sort, req.desc)
        sheet = _Sheet(wb, fmt, "Readings")
        sheet.columns(spec)
        sheet.ws.freeze_panes(1, 1)
        sheet.header([name for name, _, _ in spec])

        def write_chunk(records):
            for rec in records:
                sheet.row(to_values(rec))

        async with pool.acquire() as conn, conn.transaction():
            chunk = []
            async for rec in conn.cursor(sql, *args, prefetch=CHUNK):
                chunk.append(rec)
                if len(chunk) >= CHUNK:
                    await asyncio.to_thread(write_chunk, chunk)
                    chunk = []
            if chunk:
                await asyncio.to_thread(write_chunk, chunk)

        if sheet.rows > 1:
            sheet.ws.autofilter(0, 0, sheet.rows - 1, len(spec) - 1)
        await asyncio.to_thread(wb.close)
    except BaseException:
        os.unlink(path)
        raise
    return path


def export_filename(req: ExportRequest) -> str:
    fmt = "%Y-%m-%d_%H%M"
    a, b = _local(req.filter.start), _local(req.filter.end)
    return f"temphum_{a.strftime(fmt)}_to_{b.strftime(fmt)}.xlsx"
