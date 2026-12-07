-- 002_history_indexes.sql
-- Index changes for keeping data forever, measured on one year of data for
-- 72 sensors (7.6 M rows):
--
-- 1. Range table sorted by time ("ORDER BY ts LIMIT 100"): a BRIN index cannot
--    return rows in order, so PostgreSQL scanned and sorted the whole range.
--    A B-tree on (ts, sensor_id) returns the first page directly.
-- 2. Long-range graph of one sensor: its rows are interleaved with 71 other
--    sensors across the whole table, so the query read nearly every page.
--    Including temperature and humidity in the primary key index lets graph
--    queries be answered from the index alone (index-only scan).

DROP INDEX IF EXISTS readings_ts_brin;
CREATE INDEX readings_ts_idx ON readings (ts, sensor_id);

ALTER TABLE readings
    DROP CONSTRAINT readings_pkey,
    ADD CONSTRAINT readings_pkey PRIMARY KEY (sensor_id, ts) INCLUDE (temperature, humidity);
