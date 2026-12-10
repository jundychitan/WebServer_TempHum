# Temperature & Humidity Monitoring Portal: Architecture (Task 1)

Status: Tasks 1–4 are done.
- Task 1: stack, database schema and the MQTT listener.
- Task 2: the history API (section 4).
- Task 3: the dashboard (section 6).
- Task 4: data export page and Excel files (section 7).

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
| Backend          | **Python 3.11+, FastAPI, aiomqtt, asyncpg** in **one Uvicorn process** on port 8000 | One async process does all the server work: MQTT subscriber, time broadcaster, REST API, WebSocket push and static file serving. There is no separate worker or message queue to run. asyncpg is the fastest PostgreSQL driver for Python. Excel export uses `XlsxWriter` in constant-memory mode: it streams rows to disk and was about twice as fast as `openpyxl`'s write-only mode in a 100,000-row benchmark. |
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
3. **Sensor identity is `mac`**, as the firmware recommends. `name`, `ip`, `location`, limits and intervals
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
- **`sensors.name` is the sensor name set on the device** (Program Settings, `"name"` in the
  payload, firmware from 2026-12-09; migration 003). It is updated whenever the device changes it.
  When it is empty, or the firmware is older, the portal shows `device_id` instead. Names are labels
  only: history stays with the MAC, and the Excel export and tables always show the current name.
- **`locations.display_name` / `sort_order` and `sensors.enabled`** are admin-only fields.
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
which the xlsx export reuses). Time parameters are ISO 8601. A time **without an offset is
PHT**, as on the devices: `from=2026-12-07T08:00` means 08:00 PHT. Ranges are `from ≤ ts < to`. Values
are rounded to 2 decimals.

| Endpoint | Purpose | Response |
|---|---|---|
| `GET /api/locations` | Location list with sensor counts | `[{id, name, display_name, sort_order, sensor_count}]` |
| `GET /api/sensors?location_id=` | Sensor metadata for search and the detail-view sensor switcher | `[{id, mac, device_id, display_name, location_id, location, limits…, connection_status, last_seen, last_recorded}]` |
| `GET /api/sensors/{id}` | One sensor | same fields |
| `GET /api/sensors/{id}/history?from&to&bucket=auto\|raw\|<s>` | Detail graphs (default: last 24 h) | Arrays ready for uPlot: `t` (Unix s), `temperature`, `humidity`, plus `limits` and `bucket_s`. Raw readings while the range has ≤ 1,500 points, otherwise averages per bucket (15 min … 1 day) with `t_min/t_max/h_min/h_max` for min–max bands |
| `GET /api/locations/{id}/sparklines?hours=24&bucket_min=15` | Card sparklines for one location group | `{sensors: {sensor_id: {t, temperature, humidity}}}`. Live-only sensors are absent |
| `GET /api/readings?from&to&location_id…&sensor_id…&include_simulated&interval&sort&order&page&page_size` | Range-extraction table | `{total, pages, page, export_max_rows, items: [{ts (PHT), sensor_name, mac, location, temperature, humidity, statuses, simulated}]}`. `sort` is one of `ts, temperature, humidity, location, sensor, temperature_status, humidity_status`; `page_size` ≤ 1000. With `interval` (300, 900, 1800, 3600, 10800, 21600, 43200 or 86400 s) rows are averages per sensor and interval with min/max, `readings`, `alarm_readings` and `error_readings` (status columns cannot be sorted then) |
| `GET /api/readings/summary?from&to&…filters` | Per-sensor statistics | `{readings, items: [{sensor, location, readings, first_ts, last_ts, min/avg/max per quantity, low/high counts per quantity, error_count, limits}]}` |
| `GET /api/compare?from&to&sensor_id…(1–8)` | Comparison graphs | One shared time grid `t` and per sensor `temperature`/`humidity` arrays (averages; the bucket grows with the range, `bucket_s`) |
| `GET /api/export.xlsx?…same as /api/readings without paging` | Excel download | `.xlsx` with a Summary sheet and a Readings sheet (same rows and order as the table). 413 above `EXPORT_MAX_ROWS` (default 1,000,000), 429 while another export is running |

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
│   │   ├── api/               routes.py (history, sparklines, range table, summary, compare, xlsx),
│   │   │                      queries.py (shared SQL), export.py (streaming Excel writer)
│   │   ├── auth.py            sign-in sessions, role checks, login throttling
│   │   ├── permissions.py     roles and what each may do
│   │   ├── security.py        scrypt password hashes, session tokens
│   │   ├── users_cli.py       shell recovery (temphum-users)
│   │   └── static/            built dashboard (output of frontend/, committed)
│   ├── migrations/001_initial.sql, 002_history_indexes.sql
│   ├── tests/test_payload.py, test_api.py (integration, needs TEST_DATABASE_URL)
│   ├── tools/simulate_sensors.py   72-sensor load generator
│   ├── requirements.txt / requirements-dev.txt / .env.example
├── frontend/                  Svelte 5 + Vite + uPlot dashboard source
│   └── src/
│       ├── lib/               live.svelte.js (WebSocket store), router, api, format (PHT), status rules,
│                              chart.js (shared uPlot axes/limits), theme
│       └── components/        Dashboard, LocationGroup, SensorCard, Sparkline, SensorDetail, TimeSeriesChart,
│                              Export, SensorPicker, ReadingsTable, SummaryTable, CompareChart
├── deploy/mosquitto/          broker config + ACL
└── docs/ARCHITECTURE.md
```

---

## 6. Dashboard (Task 3)

The layout follows the reference design `thg-monitoring-working/index.html`: a dark sidebar with
the sections, a sticky page header (title, LIVE badge, time of the newest reading, PHT clock), white
cards with slate borders, tinted status badges and monospace figures. Below 900 px the sidebar
becomes a top strip with scrollable tabs. Light and dark mode follow the browser setting.

| Page | Address | Content |
|------|---------|---------|
| Overview | `#/` | 6 KPI cards (locations, sensors, online, offline, normal, alarms + errors); one card per location (average temperature and humidity of current readings, online count, status badges); "Needs attention" list (alarm > error > offline > no data, 12 shown, 5 on phones) |
| Live readings | `#/live?state=attention\|alarm\|error\|down\|ok` | Every sensor in one sortable table with search, location and status filters |
| Locations | `#/locations[/<name>]` | One tab per location (plus All): sensor cards with 24 h sparklines |
| Sensor trends | `#/sensor/<id>` | Detail view (below) |
| Data export | `#/export?...` | Section 7, plus Print / PDF of the shown tab |

```
┌──────────┬───────────────────────────────────────────────────────────────────┐
│ DEC      │ Overview [LIVE]                        Last data 14:32  14:32 PHT │
│ TempHum  ├───────────────────────────────────────────────────────────────────┤
│▌Overview │ [Locations 8][Sensors 73][Online 72][Offline 1][Normal 34][Alarms]│
│ Live     │ ┌─────────────┐┌─────────────┐┌─────────────┐  ┌───────────────┐ │
│ Locations│ │▓ Cold Room ▓││▓ Laboratory▓││▓ Office    ▓│  │Needs attention│ │
│ Export   │ │ 25.6 °C 53 %││ 22.4 °C 58 %││ 27.2 °C 51 %│  │▲Alarm Room 1  │ │
│          │ │ Online 9/10 ││ Online 9/9  ││ Online 9/9  │  │○Offline …     │ │
│ ● Live   │ └─────────────┘└─────────────┘└─────────────┘  └───────────────┘ │
└──────────┴───────────────────────────────────────────────────────────────────┘
```

Chart colours are not taken from the reference: temperature stays orange and humidity blue (the
validated series colours), and limits come from the devices, so there is no global threshold page.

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
  Alarms are found on the overview, in the live table (sortable by status) and in the counts in
  each group header instead. Collapsed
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

## 7. Data export (Task 4)

Page `#/export` (header link "Data export"; the detail view's "Export this range…" opens it
pre-filled with that sensor and range). The address bar keeps the query, so a link reproduces it.

- **Query:** From/To in PHT (`to` is exclusive) with quick ranges (Last 24 h, Today, Yesterday, Last
  7 days, This month, Last month); a sensor picker grouped by location (ticking a location ticks all
  of its sensors, nothing ticked = all sensors); rows as every reading or 5-minute … daily
  averages; include or exclude simulated data. **Show data** applies the query.
- **Table:** sorting and paging run in PostgreSQL, 100 rows per page; any column with an arrow
  sorts. Every reading shows both statuses; averaged rows show avg, min–max, readings outside
  limits and sensor errors.
- **Graphs:** one temperature and one humidity chart, one line per sensor (up to 8: the validated
  categorical palette has 8 colours that stay distinguishable for colour-blind readers when drawn as
  lines). A sensor keeps its colour while it stays selected. Limit lines appear when all selected
  sensors share the same limits.
- **Summary:** per sensor count, first/last reading, min/avg/max, readings below/above limits and
  sensor errors (sortable).
- **Excel:** the same rows in the same order as the table, plus a Summary sheet with the query
  and the per-sensor statistics. Times are wall-clock PHT cells formatted `yyyy-mm-dd hh:mm:ss`,
  values are numbers with 2 decimals, the header row is frozen and has filters.
  - **How it is built:** rows stream from a server-side cursor in 5,000-row chunks into
    XlsxWriter's constant-memory writer, each chunk in a worker thread, so MQTT ingestion and the
    live feed keep running.
  - **Measured on 30 days of 72 sensors (622,327 rows):** the file was built in 39 s, 30 MB, with
    the process using under 70 MB of memory, and `/api/health` answered in under 0.1 s meanwhile.
  - **Limits:** one export runs at a time. The row limit (`EXPORT_MAX_ROWS`, default 1,000,000)
    stays under Excel's 1,048,576 rows per sheet; for longer periods use averaged rows.
- **Query speed** on the same 30 days: table pages 0.02–0.4 s (sorting averaged rows is the
  slowest), summary 0.2 s, comparison graphs 0.1 s.

---

## 8. Users and roles

Sign-in replaces the earlier single HTTP Basic password (migration `004_users.sql`, `app/auth.py`,
`app/api/accounts.py`).

| Role | View data | Reports / Excel | Sensor settings, device page links | User management |
|------|:-:|:-:|:-:|:-:|
| System Admin (`admin`) | ✓ | ✓ | ✓ | ✓ |
| Facilities Manager (`manager`) | ✓ | ✓ | ✓ | |
| Engineer (`engineer`) | ✓ | ✓ | read-only: IP shown as text | |

- **Enforced on the server.** Every `/api` and `/ws` request needs a session
  (`AuthMiddleware`); routes declare the permission they need (`require(...)`). The UI hides
  menu items and buttons the role cannot use, and shows "Not available for your role" for a typed URL.
- **Sessions.** Random 256-bit token in an HttpOnly, SameSite=Strict cookie (Secure over HTTPS);
  the database stores its SHA-256 only. Sessions end after 7 days unused or 30 days in any case,
  at sign-out, password reset or change (other browsers), deactivation and deletion. Role changes
  apply to the next request; an open live feed re-checks its session every 60 s.
- **Passwords.** scrypt (N=2^15, r=8, p=1, per-user salt), at least 8 characters. Unknown user
  names take as long to reject as wrong passwords. After 5 failed attempts for a name, each further
  attempt must wait 30 s, doubling up to 15 min.
- **Safety rules.** Admins cannot change their own role, deactivate or delete themselves, and the
  last active System Admin cannot be removed or demoted.
- **First admin.** When the `users` table is empty, startup creates System Admin
  `PORTAL_USERNAME` with `PORTAL_PASSWORD` (the installer's generated password), so existing
  logins keep working. Without users and without `PORTAL_PASSWORD` (development only) the portal
  stays open, as before.
- **Audit trail** (`audit_log`): sign-ins, failed sign-ins, user changes, sensor and location
  settings; the latest 100 are listed on the User management page.

### Sensor settings and device pages

The transmitters keep their own settings (limits, intervals, name, location) and accept changes
only on their built-in web page; their firmware does not take settings over MQTT. So the portal:

- links each sensor's IP address (`sensors.ip`, reported in every reading) to `http://<ip>/`
  in a new tab: cards, live table, detail page ("Device settings") and Sensor settings page.
  The link works from a computer that can reach the sensors' network. Engineers see the address
  as text.
- keeps two portal-side settings (Admin and Facilities Manager, `app/api/settings.py`):
  hide/show a sensor on the dashboard (`sensors.enabled`; saved readings stay exportable) and
  the name shown for a location (`locations.display_name`; the name the devices send is unchanged).
  Both update open dashboards at once.

Changing device settings from the portal would need an MQTT configuration topic in the
firmware (`jundychitan/esp32_rtu`) plus access rules for it; not done.

| Endpoint | Who |
|----------|-----|
| `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | anyone |
| `POST /api/auth/password` (own password) | signed in |
| `GET/POST /api/users`, `PATCH/DELETE /api/users/{id}`, `GET /api/audit` | System Admin |
| `PATCH /api/sensors/{id}/settings` `{enabled}`, `PATCH /api/locations/{id}` `{display_name}` | Admin, Facilities Manager |
| everything else (`GET`) | signed in |

## 9. Running locally

See the [README](../README.md#quick-start).

## 10. Next steps

1. ~~Task 2: History API~~ (done, section 4).
2. ~~Task 3: Frontend dashboard~~ (done, section 6).
3. ~~Task 4: Range extraction page and xlsx export~~ (done, section 7).
4. ~~Task 5: Deployment~~ (done early, see [DEPLOYMENT.md](DEPLOYMENT.md)).
   - `deploy/install.sh` installs and updates everything.
   - Sign-in with users and roles (section 8).
   - HTTPS: `DOMAIN=<host> install.sh` puts Apache with a free Let's Encrypt certificate in front of
     the app, which then listens on localhost only. Apache rather than Caddy, because servers like
     the test server already run Apache on port 80.
5. Later: off-server backup copies.
