# Temperature & Humidity Monitoring Portal

Web portal for the ESP32 RTU temperature/humidity transmitters
([esp32_rtu](https://github.com/jundychitan/esp32_rtu)). Readings arrive over MQTT. Every reading
is shown live, and readings flagged `"record": true` are saved to PostgreSQL for graphs and Excel
export.

**Stack:** Mosquitto · Python FastAPI (MQTT listener, REST and WebSocket in one process) · PostgreSQL
· Svelte + uPlot (dashboard). See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the
rationale, schema and roadmap.

## Status

| Part | State |
|------|-------|
| Database schema (`backend/migrations/001_initial.sql`) | done, applied automatically at startup |
| MQTT listener: live state, conditional recording, online/offline, time sync broadcast | done |
| `GET /api/health`, `GET /api/live`, `WS /ws/live` | done |
| History API: sensor graphs (auto-downsampled), location sparklines, sortable/paged range table | done, see [API](docs/ARCHITECTURE.md#4-history-api-task-2) |
| Deployment: one-script install/update (Mosquitto, PostgreSQL, systemd, backups, firewall, portal login, optional HTTPS with a free certificate) | done, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) |
| Dashboard: sensors grouped by location, live cards with 24 h sparklines, alarm/error/offline filters, detail view with temperature and humidity charts (24 h / 7 d / 30 d), sensor switcher, data table, dark mode, mobile layout | done, see [Dashboard](docs/ARCHITECTURE.md#6-dashboard-task-3) |
| Data export page: date/time range (PHT) with quick ranges, sensor picker, every reading or 5 min … daily averages, sortable paged table, per-sensor summary, comparison graphs (up to 8 sensors), Excel download | done, see [Data export](docs/ARCHITECTURE.md#7-data-export-task-4) |
| Users and roles: sign-in page, System Admin / Facilities Manager / Engineer, user management, audit trail, sensor settings (hide sensors, location names), clickable sensor IPs to each device's web page | done, see [Users and roles](docs/ARCHITECTURE.md#8-users-and-roles) |

## Frontend development

The dashboard source is in `frontend/` (Svelte 5 + Vite + uPlot). The build output is committed to
`backend/app/static/`, so the server needs no Node.js. After changing the frontend:

```bash
cd frontend && npm install && npm run check && npm run build
```

`npm run dev` serves the dashboard on port 5173 with `/api` and `/ws` proxied to the backend on
port 8000.

## Deploy to a server

```bash
curl -fsSL https://raw.githubusercontent.com/jundychitan/WebServer_TempHum/claude/nice-feynman-xugjv9/deploy/install.sh -o install.sh
```

```bash
sudo bash install.sh
```

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for details, device settings and backups.

## Quick start (development)

Requirements: Python 3.11+, PostgreSQL 14+, and an MQTT broker (Mosquitto).

```bash
# 1. Database
sudo -u postgres psql -c "CREATE ROLE temphum LOGIN PASSWORD 'CHANGE_ME'" \
                      -c "CREATE DATABASE temphum OWNER temphum"

# 2. Backend
cd backend
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # set DATABASE_URL and the MQTT credentials
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Open `http://<server>:8000/` to see the sensors arrive, grouped by location.
`http://<server>:8000/api/health` shows the listener and database state.

### Test without devices

```bash
python tools/simulate_sensors.py --host localhost --sensors 72 --interval 10 --record-min 5
```

### Tests

```bash
pip install -r requirements-dev.txt && pytest
```

The API integration tests need an empty, throwaway PostgreSQL database. **They wipe it.**

```bash
TEST_DATABASE_URL=postgresql://temphum:temphum@localhost:5432/temphum_test pytest
```

Data is kept forever (about 1.3 GB/year for 72 sensors), so schedule a nightly `pg_dump` backup.

## Device configuration

Point each transmitter (Device Configuration page) at the server's MQTT broker:

- Port 1883, with the device username and password.
- Keep the default base topic `esp32rtu/<MAC>`.

The server subscribes to `esp32rtu/#`. If you give devices a different base topic, add it to
`MQTT_TOPICS`. The server publishes the time to `server_data/timeSync` every 30 s, and the devices
need this to set their clocks.

Broker config and ACL: [`deploy/mosquitto/`](deploy/mosquitto).
