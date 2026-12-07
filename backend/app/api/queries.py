"""SQL builders for historical data, shared by the JSON API and the xlsx export.

Only recorded readings (record == true) exist in the database, so sensors that
are live-only never appear in history, graphs or exports.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

# Bucket sizes offered for downsampling, in seconds (5 min .. 1 day)
BUCKET_STEPS = [300, 900, 1800, 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400]
# Raw readings are returned while the series stays under this many points
MAX_RAW_POINTS = 1500
# Buckets are aligned to local midnight (PHT, UTC+8)
BUCKET_ORIGIN = "2000-01-01T00:00:00+08:00"


def choose_bucket(start: datetime, end: datetime, record_interval_s: int = 300) -> int | None:
    """None (raw) when the expected point count is small, else a bucket size in seconds."""
    span = (end - start).total_seconds()
    if span / max(record_interval_s, 60) <= MAX_RAW_POINTS:
        return None
    wanted = span / MAX_RAW_POINTS
    return next((b for b in BUCKET_STEPS if b >= wanted), BUCKET_STEPS[-1])


SERIES_RAW_SQL = """
    SELECT extract(epoch FROM ts)::float8 AS t, temperature, humidity,
           temperature_status::text AS ts_status, humidity_status::text AS h_status
    FROM readings
    WHERE sensor_id = $1 AND ts >= $2 AND ts < $3
    ORDER BY ts
"""

SERIES_BUCKET_SQL = f"""
    SELECT extract(epoch FROM date_bin($4 * interval '1 second', ts, '{BUCKET_ORIGIN}'))::float8 AS t,
           avg(temperature)::real AS temperature, min(temperature) AS t_min, max(temperature) AS t_max,
           avg(humidity)::real    AS humidity,    min(humidity)    AS h_min, max(humidity)    AS h_max,
           count(*) AS n
    FROM readings
    WHERE sensor_id = $1 AND ts >= $2 AND ts < $3
    GROUP BY 1 ORDER BY 1
"""

# Sparklines for every enabled sensor currently in a location. Filtering on the
# sensor's *current* location (not readings.location_id) keeps a moved sensor's
# full 24 h line on its new card; the PK (sensor_id, ts) index serves it.
SPARKLINES_SQL = f"""
    SELECT r.sensor_id,
           extract(epoch FROM date_bin($3 * interval '1 second', r.ts, '{BUCKET_ORIGIN}'))::float8 AS t,
           avg(r.temperature)::real AS temperature, avg(r.humidity)::real AS humidity
    FROM readings r
    WHERE r.sensor_id = ANY (SELECT id FROM sensors WHERE location_id = $1 AND enabled)
      AND r.ts >= $2
    GROUP BY 1, 2 ORDER BY 1, 2
"""

# Columns the readings table can be sorted by -> SQL expression (whitelist)
SORT_COLUMNS = {
    "ts": "r.ts",
    "temperature": "r.temperature",
    "humidity": "r.humidity",
    "location": "location",
    "sensor": "sensor_name",
    "temperature_status": "r.temperature_status",
    "humidity_status": "r.humidity_status",
}


@dataclass
class RangeFilter:
    start: datetime
    end: datetime
    location_ids: list[int] = field(default_factory=list)
    sensor_ids: list[int] = field(default_factory=list)
    include_simulated: bool = True

    def where(self) -> tuple[str, list]:
        args: list = [self.start, self.end]
        clauses = ["r.ts >= $1", "r.ts < $2"]
        if self.location_ids:
            args.append(self.location_ids)
            clauses.append(f"r.location_id = ANY(${len(args)}::smallint[])")
        if self.sensor_ids:
            args.append(self.sensor_ids)
            clauses.append(f"r.sensor_id = ANY(${len(args)}::int[])")
        if not self.include_simulated:
            clauses.append("NOT r.simulated")
        return " AND ".join(clauses), args


READING_COLUMNS = """
    r.ts, r.sensor_id, upper(s.mac::text) AS mac, s.device_id,
    coalesce(s.name, s.device_id) AS sensor_name,
    coalesce(l.display_name, l.name, 'Unassigned') AS location,
    r.temperature, r.humidity,
    r.temperature_status::text AS temperature_status, r.humidity_status::text AS humidity_status,
    r.ts_from_device, r.simulated
"""
READING_FROM = """
    FROM readings r
    JOIN sensors s ON s.id = r.sensor_id
    LEFT JOIN locations l ON l.id = r.location_id
"""


def readings_query(f: RangeFilter, sort: str = "ts", desc: bool = False,
                   limit: int | None = None, offset: int = 0) -> tuple[str, list]:
    """SELECT for the extraction table (paged) and for the export (limit=None)."""
    where, args = f.where()
    d = "DESC" if desc else "ASC"
    if sort == "ts":
        # Exactly the (ts, sensor_id) index order (scanned backwards for DESC),
        # so a page is read straight from the index without sorting the range
        order_by = f"r.ts {d}, r.sensor_id {d}"
    else:
        order_by = f"{SORT_COLUMNS[sort]} {d} NULLS LAST, r.ts {d}, r.sensor_id {d}"
    sql = f"SELECT {READING_COLUMNS} {READING_FROM} WHERE {where} ORDER BY {order_by}"
    if limit is not None:
        args = [*args, limit, offset]
        sql += f" LIMIT ${len(args) - 1} OFFSET ${len(args)}"
    return sql, args


def readings_count_query(f: RangeFilter) -> tuple[str, list]:
    where, args = f.where()
    return f"SELECT count(*) FROM readings r WHERE {where}", args


# ---- averaged rows (table/export with an interval) ------------------------------
# Intervals offered for averaged tables and exports, in seconds
EXPORT_INTERVALS = (300, 900, 1800, 3600, 3 * 3600, 6 * 3600, 12 * 3600, 86400)

# Sortable columns of averaged rows (status columns do not exist there)
BUCKET_SORT_COLUMNS = {
    "ts": "b.ts",
    "temperature": "b.temperature",
    "humidity": "b.humidity",
    "location": "location",
    "sensor": "sensor_name",
}

_ALARM = "('LOW', 'HIGH')"


def _bucket_inner(f: RangeFilter) -> tuple[str, list]:
    where, args = f.where()
    args = [*args, None]           # placeholder for the bucket size, set by the caller
    b = len(args)
    sql = f"""
        SELECT date_bin(${b} * interval '1 second', r.ts, '{BUCKET_ORIGIN}') AS ts,
               r.sensor_id, r.location_id,
               avg(r.temperature)::real AS temperature,
               min(r.temperature) AS temperature_min, max(r.temperature) AS temperature_max,
               avg(r.humidity)::real AS humidity,
               min(r.humidity) AS humidity_min, max(r.humidity) AS humidity_max,
               count(*) AS readings,
               count(*) FILTER (WHERE r.temperature_status IN {_ALARM}
                                   OR r.humidity_status IN {_ALARM}) AS alarm_readings,
               count(*) FILTER (WHERE r.temperature_status = 'SENSOR_ERROR') AS error_readings,
               bool_or(r.simulated) AS simulated
        FROM readings r WHERE {where}
        GROUP BY 1, 2, 3
    """
    return sql, args


def bucketed_readings_query(f: RangeFilter, bucket_s: int, sort: str = "ts", desc: bool = False,
                            limit: int | None = None, offset: int = 0) -> tuple[str, list]:
    """Averages per sensor and interval (aligned to PHT midnight), with min/max."""
    inner, args = _bucket_inner(f)
    args[-1] = bucket_s
    d = "DESC" if desc else "ASC"
    order_by = f"{BUCKET_SORT_COLUMNS[sort]} {d} NULLS LAST, b.ts {d}, b.sensor_id {d}"
    sql = f"""
        SELECT b.*, upper(s.mac::text) AS mac, s.device_id,
               coalesce(s.name, s.device_id) AS sensor_name,
               coalesce(l.display_name, l.name, 'Unassigned') AS location
        FROM ({inner}) b
        JOIN sensors s ON s.id = b.sensor_id
        LEFT JOIN locations l ON l.id = b.location_id
        ORDER BY {order_by}
    """
    if limit is not None:
        args = [*args, limit, offset]
        sql += f" LIMIT ${len(args) - 1} OFFSET ${len(args)}"
    return sql, args


def bucketed_count_query(f: RangeFilter, bucket_s: int) -> tuple[str, list]:
    inner, args = _bucket_inner(f)
    args[-1] = bucket_s
    return f"SELECT count(*) FROM ({inner}) b", args


# ---- per-sensor summary over a range ---------------------------------------------
def summary_query(f: RangeFilter) -> tuple[str, list]:
    where, args = f.where()
    sql = f"""
        SELECT r.sensor_id, upper(s.mac::text) AS mac, s.device_id,
               coalesce(s.name, s.device_id) AS sensor_name,
               coalesce(l.display_name, l.name, 'Unassigned') AS location,
               count(*) AS readings, min(r.ts) AS first_ts, max(r.ts) AS last_ts,
               min(r.temperature) AS temperature_min, avg(r.temperature)::real AS temperature_avg,
               max(r.temperature) AS temperature_max,
               min(r.humidity) AS humidity_min, avg(r.humidity)::real AS humidity_avg,
               max(r.humidity) AS humidity_max,
               count(*) FILTER (WHERE r.temperature_status = 'LOW')  AS temperature_low_count,
               count(*) FILTER (WHERE r.temperature_status = 'HIGH') AS temperature_high_count,
               count(*) FILTER (WHERE r.humidity_status = 'LOW')     AS humidity_low_count,
               count(*) FILTER (WHERE r.humidity_status = 'HIGH')    AS humidity_high_count,
               count(*) FILTER (WHERE r.temperature_status = 'SENSOR_ERROR') AS error_count,
               bool_or(r.simulated) AS simulated,
               s.temp_low, s.temp_high, s.hum_low, s.hum_high
        FROM readings r
        JOIN sensors s ON s.id = r.sensor_id
        LEFT JOIN locations l ON l.id = s.location_id
        WHERE {where}
        GROUP BY r.sensor_id, s.id, l.id
        ORDER BY lower(coalesce(l.display_name, l.name, 'Unassigned')), lower(coalesce(s.name, s.device_id))
    """
    return sql, args


# ---- several sensors on one time grid (comparison graphs) ---------------------------
def compare_series_query(f: RangeFilter, bucket_s: int) -> tuple[str, list]:
    where, args = f.where()
    args = [*args, bucket_s]
    sql = f"""
        SELECT r.sensor_id,
               extract(epoch FROM date_bin(${len(args)} * interval '1 second', r.ts, '{BUCKET_ORIGIN}'))::float8 AS t,
               avg(r.temperature)::real AS temperature, avg(r.humidity)::real AS humidity
        FROM readings r WHERE {where}
        GROUP BY 1, 2 ORDER BY 2, 1
    """
    return sql, args
