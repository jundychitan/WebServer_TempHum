-- 001_initial.sql
-- Initial schema for the Temperature & Humidity Monitoring portal (PostgreSQL 14+).
--
-- Volume estimate: 72 sensors x 1 recorded reading / 5 min = ~20,700 rows/day,
-- ~7.6 M rows/year (~0.7 GB/year including indexes). Live-only readings
-- (record = false) are never stored, so the live 10 s stream costs no disk.
--
-- All timestamps are timestamptz (stored in UTC). The UI and exports display
-- them in Asia/Manila (PHT, UTC+8), the devices' time zone.

-- Limit evaluation reported by the device for each value.
CREATE TYPE limit_status AS ENUM ('OK', 'LOW', 'HIGH', 'SENSOR_ERROR');

-- Locations are taken from the "location" field the device sends. A location
-- row is created the first time a new name is seen. display_name and
-- sort_order let an admin tidy up the dashboard without reconfiguring devices.
CREATE TABLE locations (
    id           smallint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name         text        NOT NULL UNIQUE,      -- exactly as sent by the device
    display_name text,                              -- optional admin override
    sort_order   integer     NOT NULL DEFAULT 0,
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- One row per physical transmitter, identified by its factory MAC address.
-- Device-reported settings (ip, limits, intervals) are the latest values seen.
CREATE TABLE sensors (
    id                  integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    mac                 macaddr     NOT NULL UNIQUE,   -- "A4:CF:12:34:56:78"
    device_id           text        NOT NULL,          -- "A4CF12345678" (MAC without colons)
    name                text,                          -- optional friendly name (admin)
    location_id         smallint    REFERENCES locations (id),
    mqtt_base_topic     text,                          -- e.g. "esp32rtu/A4CF12345678"
    ip                  inet,
    temp_low            real,
    temp_high           real,
    hum_low             real,
    hum_high            real,
    read_interval_s     integer,
    record_interval_min integer,
    simulated           boolean     NOT NULL DEFAULT false,
    enabled             boolean     NOT NULL DEFAULT true,  -- admin can hide a sensor
    connection_status   text CHECK (connection_status IN ('online', 'offline')),
    status_changed_at   timestamptz,
    first_seen          timestamptz NOT NULL DEFAULT now(),
    last_seen           timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX sensors_location_idx ON sensors (location_id);
CREATE INDEX sensors_base_topic_idx ON sensors (mqtt_base_topic);

-- Recorded readings: only messages with "record": true.
--
-- ts           canonical reading time. The device time when the device clock is
--              synced (minute-aligned for recorded readings), otherwise the time
--              the server received the message.
-- location_id  location at the time of the reading, so history and exports stay
--              correct after a sensor is moved.
-- temperature / humidity are NULL when the device reported SENSOR_ERROR.
CREATE TABLE readings (
    sensor_id          integer      NOT NULL REFERENCES sensors (id),
    ts                 timestamptz  NOT NULL,
    location_id        smallint     REFERENCES locations (id),
    temperature        real,
    humidity           real,
    temperature_status limit_status NOT NULL,
    humidity_status    limit_status NOT NULL,
    ts_from_device     boolean      NOT NULL,   -- false = server receive time used
    received_at        timestamptz  NOT NULL,
    rssi               smallint,
    simulated          boolean      NOT NULL DEFAULT false,
    PRIMARY KEY (sensor_id, ts)                 -- also rejects duplicate deliveries
);

-- (sensor_id, ts) primary key: per-sensor 24 h graphs and range queries.
-- BRIN on ts: very small index for "all sensors between A and B" exports,
-- effective because rows arrive in time order.
CREATE INDEX readings_ts_brin ON readings USING brin (ts);
-- Location-wide history (location sparklines, location-filtered exports).
CREATE INDEX readings_location_ts_idx ON readings (location_id, ts);

-- Connection history from the retained <base>/status topic (online/offline,
-- including the broker-published Last Will). Low volume.
CREATE TABLE sensor_events (
    id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    sensor_id integer     NOT NULL REFERENCES sensors (id),
    ts        timestamptz NOT NULL DEFAULT now(),
    event     text        NOT NULL,      -- 'online' | 'offline'
    detail    text
);

CREATE INDEX sensor_events_sensor_ts_idx ON sensor_events (sensor_id, ts);
