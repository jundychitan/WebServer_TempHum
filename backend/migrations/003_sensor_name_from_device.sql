-- Firmware from 2026-12-09 sends the sensor name set on the device's Program
-- Settings page ("name" in the payload). It is stored in sensors.name, which
-- was reserved for a portal-side name that was never built.
COMMENT ON COLUMN sensors.name IS
    'Sensor name from the device (Program Settings); NULL when not set. The portal shows device_id instead.';
