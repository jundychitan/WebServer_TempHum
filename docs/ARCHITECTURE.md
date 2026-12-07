# Temperature & Humidity Monitoring Portal: Architecture (Task 1)

Status: Tasks 1–3 are done.
- Task 1: stack, database schema and the MQTT listener.
- Task 2: the history API (section 4).
- Task 3: the dashboard (section 6).

Both are implemented in `backend/`.

## Decisions

| Question | Decision | Effect |
|---|---|---|
| Device MQTT base topic | Default `esp32rtu/<MAC>` on all devices | Server subscribes to `esp32rtu/#` (`MQTT_TOPICS`) |
| Readings from devices in simulation mode | **Save them** | `STORE_SIMULATED=true`. Rows carry `simulated = true`, and the range query and export can exclude them (`include_simulated=false`) |
| Data retention | **Keep forever** | No deletion job. Indexes are sized for multi-year data (migration 002); see "Growth" in section 3 |

---

## 1. Recommended technical stack

| Layer            | Choice                                             | Why |
|------------------|----------------------------------------------------|-----|
| MQTT broker      | **Mosquitto 2.x** (distro package)                 | Uses about 5 MB RAM and handles thousands of clients. Retained messages and Last Will are exactly what the firmware's `<base>/status` uses. Free, and needs very little administration. |
| Backend          | **Python 3.11+, FastAPI, aiomqtt, asyncpg** in **one Uvicorn process** on port 8000 | One async process does all the server work: MQTT subscriber, time broadcaster, REST API, WebSocket push and static file serving. There is no separate worker or message queue to run. asyncpg is the fastest PostgreSQL driver for Python. Excel export uses `openpyxl` (write-only mode streams large files), which is mature on Python. |
| Database         | **PostgreSQL 16** (plain, no extensions)           | The load is small: about 20,700 rows/day, 7.6 M/year, about 1.3 GB/year including indexes (measured). `date_bin()` downsamples data for graphs, `timestamptz` handles time zones correctly, and BRIN indexes make time-range scans cheap. TimescaleDB can be added later without schema changes if the data grows by 100x. |
| Live updates     | **WebSocket** (`/ws/live`) from the backend        | The 72 sensors send 7 messages per second; pushing them is cheaper than polling and gives instant updates. Browsers never connect to the broker directly, so broker credentials stay on the server. |
| Frontend         | **Svelte 5 + Vite**, built to static files served by FastAPI; **uPlot** for charts | No Node.js runs on the server. Svelte produces small, fast bundles, which helps phones. uPlot (about 45 KB) draws 72 sparklines plus large 24 h charts without lag, where Chart.js and ECharts slow down at this point count. |
| Reverse proxy    | **Caddy** (later, when a domain is available)      | Automatic HTTPS. Uvicorn serves port 8000 directly until then. |
| Deployment       | **One bash script** + systemd (no Docker)          | Uses the least RAM on the 1 GB test Linode, and there is no container runtime to maintain. Re-running the script updates the app. See [DEPLOYMENT.md](DEPLOYMENT.md). |

**Footprint.** The whole stack runs on the existing 1–2 GB Linode (`172.104.42.220`). Expected use:
about 80 MB for the backend, about 150 MB for PostgreSQL and about 5 MB for Mosquitto. No paid
services are needed.

**Alternatives considered.**
- **SQLite.** Cheaper still, but it handles concurrent reads during exports less well, and its
  time-bucketing is weaker.
- **InfluxDB.** A better fit only at much higher write rates. It adds a second query language and
  more RAM.
- **Node-RED or Grafana.** Fast to prototype, but they cannot meet the custom grouping, export and UX
  requirements cleanly.

---

## 2. Data flow

```
 ESP32 RTU ──MQTT──▶ Mosquitto ──▶ backend (FastAPI process)
   <base>/data   (every read interval, ~10 s)     ├─ MqttListener ─┬─▶ LiveState (memory) ──▶ WebSocket ─▶ browsers
   <base>/status (retained online/offline + LWT)  │                └─▶ RecordWriter (only record==true) ─▶ PostgreSQL
   ◀── server_data/timeSync (every 30 s) ─────────┘   REST API (history, export) ◀──────────────────────── PostgreSQL
```

Rules implemented by the listener (`backend/app/mqtt/listener.py`):

1. **Every** `<base>/data` message updates the in-memory live state and is pushed to WebSocket
   clients, whatever its `record` flag.
2. **Only `record == true`** messages are saved to `readings`. Live-only readings never reach the
   database, so the 10 s stream costs no disk.
3. **Sensor identity is `mac`**, as the firmware recommends. `ip`, `location`, limits and intervals
   are the device's latest values. The sensor row is updated only when one of these changes, not
   every 10 s.
4. **Reading timestamp.** The device `time` is used when present and within 5 minutes of the server
   clock. The firmware takes recorded readings exactly on the minute, so all sensors line up on the
   same timestamps, which makes multi-sensor graphs and exports clean. When `time` is `null` (clock
   not synced yet), the server receive time is used and `ts_from_device = false`.
5. **Time sync.** The server publishes `{"time": "2026-12-07T16:30:00+08:00"}` to
   `server_data/timeSync` every 30 s, not retained. **Without this the devices never set their
   clocks**, so the listener must stay running. Messages are not retained so that a device
   connecting later never syncs to a stale time.
6. **Online/offline.** The retained `<base>/status` message (including the broker's Last Will
   `offline`) updates `sensors.connection_status` and logs to `sensor_events`. The UI also marks a
   sensor *stale* when no data arrived for `max(3 × interval_s, 60 s)`. This catches a device that
   is connected but whose sensor or loop has stopped.
7. **`SENSOR_ERROR`** readings are saved with `NULL` values, so failures show up as gaps in the
   history rather than disappearing. **Simulated** readings (`"simulated": true`) are saved with a
   flag so they can be filtered out. Set `STORE_SIMULATED=false` to skip them.
8. **Resilience.** Recorded rows go through a bounded in-memory queue (50,000 rows, about 3.5 days
   for 72 sensors) and are written in batches. A database outage delays writes instead of losing
   them. MQTT reconnects with backoff. One bad payload is logged and skipped. Duplicate deliveries
   are ignored by the `(sensor_id, ts)` primary key.

---

## 3. Database schema

The full DDL is in [`backend/migrations/001_initial.sql`](../backend/migrations/001_initial.sql). It
is applied automatically at startup by a small migration runner (`schema_migrations` table).

```
locations (id, name UNIQUE, display_name, sort_order, created_at)
    ▲
    │ location_id
sensors   (id, mac UNIQUE, device_id, name, location_id, mqtt_base_topic, ip,
           temp_low, temp_high, hum_low, hum_high, read_interval_s, record_interval_min,
           simulated, enabled, connection_status, status_changed_at, first_seen, last_seen)
    ▲
    │ sensor_id
readings  (sensor_id, ts, location_id, temperature, humidity,
           temperature_status, humidity_status, ts_from_device, received_at, rssi, simulated)
           PK (sensor_id, ts) INCLUDE (temperature, humidity) · (ts, sensor_id) · (location_id, ts)
sensor_events (id, sensor_id, ts, event, detail)            -- online/offline history
```

Design decisions:

- **`readings.location_id` is a snapshot** of the location at the time of the reading. A sensor that
  is moved keeps correct history and exports for its old location.
- **`locations.display_name` / `sort_order` and `sensors.name` / `enabled`** are admin-only fields.
  They let you tidy up the dashboard without reconfiguring devices in the field.
- **Indexes match the main queries.** Migration 002 replaced the initial BRIN index after
  measuring one year of data:
  - Graph of one sensor, any range: the primary key `(sensor_id, ts)`. It *includes*
    temperature and humidity, so graph queries are answered from the index alone.
  - Range table sorted by time: `(ts, sensor_id)`. A page comes straight from the index, without
    sorting the whole range.
  - Exports filtered by location: `(location_id, ts)`.
- **Downsampling for sparklines** happens at query time, which is cheap at this size, for example:
  ```sql
  SELECT sensor_id, date_bin('15 minutes', ts, '2000-01-01') AS bucket,
         avg(temperature) AS t, avg(humidity) AS h
  FROM readings
  WHERE location_id = $1 AND ts >= now() - interval '24 hours'
  GROUP BY 1, 2 ORDER BY 1, 2;
  ```
- **Times** are stored as `timestamptz` (UTC) and shown and exported in `Asia/Manila` (PHT), the
  devices' zone.

**Growth (data is kept forever).** These figures were measured on one year of synthetic data for 72
sensors (7.6 M rows) on PostgreSQL 16:
- Storage is 1.3 GB/year (672 MB table plus 650 MB indexes), so about 13 GB after 10 years.
- Every query the dashboard uses stays under 20 ms.
- A 1-year graph of one sensor takes about 0.08 s.
- A 1-year table of all sensors takes about 0.5 s, mostly the exact row count for the pager.

At this rate no partitioning is needed for many years. The first thing to revisit, if ever, is
monthly partitioning of `readings`.

Planned refinements (not in 001/002): users and roles for the portal; an alert and acknowledgement log;
optional limit history; and, if ever needed, monthly partitioning or TimescaleDB for long retention.

---

## 4. History API (Task 2)

Implemented in `backend/app/api/` (`routes.py` for the endpoints, `queries.py` for the shared SQL,
which the xlsx export will reuse). Time parameters are ISO 8601. A time **without an offset is
PHT**, as on the devices: `from=2026-12-07T08:00` means 08:00 PHT. Ranges are `from ≤ ts < to`. Values
are rounded to 2 decimals.

| Endpoint | Purpose | Response |
|---|---|---|
| `GET /api/locations` | Location list with sensor counts | `[{id, name, display_name, sort_order, sensor_count}]` |
| `GET /api/sensors?location_id=` | Sensor metadata for search and the detail-view sensor switcher | `[{id, mac, device_id, display_name, location_id, location, limits…, connection_status, last_seen, last_recorded}]` |
| `GET /api/sensors/{id}` | One sensor | same fields |
| `GET /api/sensors/{id}/history?from&to&bucket=auto\|raw\|<s>` | Detail graphs (default: last 24 h) | Arrays ready for uPlot: `t` (Unix s), `temperature`, `humidity`, plus `limits` and `bucket_s`. Raw readings while the range has ≤ 1,500 points, otherwise averages per bucket (15 min … 1 day) with `t_min/t_max/h_min/h_max` for min–max bands |
| `GET /api/locations/{id}/sparklines?hours=24&bucket_min=15` | Card sparklines for one location group | `{sensors: {sensor_id: {t, temperature, humidity}}}`. Live-only sensors are absent |
| `GET /api/readings?from&to&location_id…&sensor_id…&include_simulated&sort&order&page&page_size` | Range-extraction table | `{total, pages, page, items: [{ts (PHT), sensor_name, mac, location, temperature, humidity, statuses, simulated}]}`. `sort` is one of `ts, temperature, humidity, location, sensor, temperature_status, humidity_status`; `page_size` ≤ 1000 |

The live view also carries `location_id` (in `/api/live` and `/ws/live`), so the dashboard can request
sparklines for a group when it scrolls into view.

## 5. Project structure

```
WebServer_TempHum/
├── backend/
│   ├── app/
│   │   ├── main.py            FastAPI app, lifespan (DB, listener, writer), /api/health, /api/live, /ws/live
│   │   ├── config.py          Settings from env / .env
│   │   ├── db.py              asyncpg pool + migration runner
│   │   ├── mqtt/
│   │   │   ├── payload.py     Payload validation (pydantic), timestamp policy, staleness
│   │   │   └── listener.py    Subscribe, dispatch data/status, time broadcast, reconnect
│   │   ├── services/
│   │   │   ├── ingest.py      SensorRegistry (upsert on change), RecordWriter (batched, retrying)
│   │   │   └── live.py        In-memory latest state, grouping by location, WebSocket fan-out
│   │   ├── api/               routes.py (history, sparklines, range table), queries.py (shared SQL)
│   │   ├── auth.py            HTTP Basic portal login (everything except /api/health)
│   │   └── static/            built dashboard (output of frontend/, committed)
│   ├── migrations/001_initial.sql, 002_history_indexes.sql
│   ├── tests/test_payload.py, test_api.py (integration, needs TEST_DATABASE_URL)
│   ├── tools/simulate_sensors.py   72-sensor load generator
│   ├── requirements.txt / requirements-dev.txt / .env.example
├── frontend/                  Svelte 5 + Vite + uPlot dashboard source
│   └── src/
│       ├── lib/               live.svelte.js (WebSocket store), router, api, format (PHT), status rules
│       └── components/        Dashboard, LocationGroup, SensorCard, Sparkline, SensorDetail, TimeSeriesChart
├── deploy/mosquitto/          broker config + ACL
└── docs/ARCHITECTURE.md
```

---

## 6. Dashboard (Task 3)

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ DEC  Temperature & Humidity Monitoring                       ● Live  14:32 PHT │
├──────────────────────────────────────────────────────────────────────────────┤
│ [Sensors 73] [● Normal 34] [● Alarms 38] [● Errors 0] [● Offline 1]          │
│ [search name/MAC/location/IP] [All locations ▾] [All|Alarms|Errors|Offline]  │
│ ▼ Cold Room  10 sensors  ● 4 alarms  ● 1 offline                             │
│ ┌───────────────┐┌───────────────┐┌───────────────┐  cards: 5/row desktop,   │
│ │A4CF12000004 ▲Alarm            │ │               │  1/row on phones          │
│ │ 19.1 °C  36.3 %RH ▼Low        │ │               │                           │
│ │ Last 24 h ~~temp~~ ~~hum~~    │ │               │                           │
│ │ Updated 2 s ago   A4:CF:…     │ │               │                           │
│ └───────────────┘└───────────────┘└───────────────┘                          │
│ ▶ Laboratory (collapsed groups load nothing)                                 │
└──────────────────────────────────────────────────────────────────────────────┘
```

- **Live values** come from `/ws/live`. Updates are batched per animation frame, so 72 sensors
  reporting every few seconds do not cause layout work per message.
- **Sparklines** (temperature and humidity, last 24 h, 15-minute buckets) load per location only
  when the group is on screen (IntersectionObserver), and refresh every 5 minutes. Off-screen groups
  also skip rendering (`content-visibility: auto`).
- **Sensor state** shown on each card, in priority order: offline (retained `status` is `offline`)
  > stale (no reading for 3 read intervals, at least 60 s) > error (`SENSOR_ERROR`) > alarm
  (value outside limits) > OK. Every state has an icon and a text label, not only a colour.
- Sensors with `record == false` show live values and the note "Live only: no saved readings".
  They have no sparkline or history.
- **Groups and cards keep a stable alphabetical order**, so live updates never make them jump.
  Alarms are found with the Alarms filter and the counts in each group header instead. Collapsed
  groups are remembered per browser.
- **Detail view** (`#/sensor/<id>`): metadata, live values with their limits, separate temperature
  and humidity charts with dashed, labelled limit lines and a min–max band when data is bucketed,
  a synced crosshair and tooltip, 24 h / 7 days / 30 days, and a paged data table. Prev/Next and a
  dropdown grouped by location switch sensors. The charts refetch every 5 minutes and shortly after
  each newly recorded reading.
- **Colours:** humidity is blue and temperature orange everywhere, in light and dark mode (dark
  mode follows the device setting). One quantity per chart, no dual axes.
- **Times** are shown in PHT (Asia/Manila) whatever the browser's time zone.

---

## 7. Running locally

See the [README](../README.md#quick-start).

## 8. Next steps

1. ~~Task 2: History API~~ (done, section 4).
2. ~~Task 3: Frontend dashboard~~ (done, section 6).
3. **Task 4: Range extraction page and xlsx export.** Uses `openpyxl` in write-only mode with
   formatted headers, PHT times and one sheet per location or a single combined sheet.
4. ~~Task 5: Deployment~~ (done early, see [DEPLOYMENT.md](DEPLOYMENT.md)).
   - `deploy/install.sh` installs and updates everything.
   - The portal is protected with a password (HTTP Basic auth, `app/auth.py`). The browser asks
     for it once and reuses it for the API and the live WebSocket.
   - HTTPS will follow once a hostname is chosen.
