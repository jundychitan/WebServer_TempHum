# Temperature & Humidity Monitoring Portal

Web portal for the ESP32 RTU temperature/humidity transmitters
([esp32_rtu](https://github.com/jundychitan/esp32_rtu)). Readings arrive over MQTT. Every reading
is shown live, and readings flagged `"record": true` are saved to PostgreSQL for graphs and Excel
export.

**Stack:** Mosquitto · Python FastAPI (MQTT listener, REST and WebSocket in one process) · PostgreSQL
· Svelte + uPlot (frontend, coming next). See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the
rationale, schema and roadmap.

## Status

| Part | State |
|------|-------|
| Database schema (`backend/migrations/001_initial.sql`) | done, applied automatically at startup |
| MQTT listener: live state, conditional recording, online/offline, time sync broadcast | done |
| `GET /api/health`, `GET /api/live`, `WS /ws/live`, temporary check page at `/` | done |
| History / sparkline / range API, dashboard UI, xlsx export, deployment | next tasks |

## Quick start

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

### Unit tests

```bash
pip install -r requirements-dev.txt && pytest
```

## Device configuration

Point each transmitter (Device Configuration page) at the server's MQTT broker:

- Port 1883, with the device username and password.
- Keep the default base topic `esp32rtu/<MAC>`.

The server subscribes to `esp32rtu/#`. If you give devices a different base topic, add it to
`MQTT_TOPICS`. The server publishes the time to `server_data/timeSync` every 30 s, and the devices
need this to set their clocks.

Broker config and ACL: [`deploy/mosquitto/`](deploy/mosquitto).
