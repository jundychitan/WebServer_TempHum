// Sensor state, derived from the live data. Order of precedence:
// offline > stale > error > alarm > ok. Old values from an offline or stale
// sensor are not counted as alarms.

/** @typedef {'offline'|'stale'|'error'|'alarm'|'ok'} SensorState */

export const STATE_INFO = {
  ok:      { label: 'OK',           icon: '✓', tone: 'good' },
  alarm:   { label: 'Alarm',        icon: '▲', tone: 'critical' },
  error:   { label: 'Sensor error', icon: '!', tone: 'warning' },
  stale:   { label: 'No data',      icon: '◷', tone: 'muted' },
  offline: { label: 'Offline',      icon: '○', tone: 'muted' },
};

// Per-value badges (temperature_status / humidity_status from the device)
export const VALUE_STATUS = {
  OK:           { label: 'OK',    icon: '✓', tone: 'good' },
  HIGH:         { label: 'High',  icon: '▲', tone: 'critical' },
  LOW:          { label: 'Low',   icon: '▼', tone: 'critical' },
  SENSOR_ERROR: { label: 'Error', icon: '!', tone: 'warning' },
};

export function isStale(sensor, now = Date.now()) {
  if (!sensor.received_at) return true;
  const limitMs = Math.max((sensor.interval_s || 0) * 3, 60) * 1000;
  return now - new Date(sensor.received_at).getTime() > limitMs;
}

/** @returns {SensorState} */
export function sensorState(sensor, now = Date.now()) {
  if (sensor.connection === 'offline') return 'offline';
  if (isStale(sensor, now)) return 'stale';
  const ts = sensor.temperature_status, hs = sensor.humidity_status;
  if (ts === 'SENSOR_ERROR' || hs === 'SENSOR_ERROR') return 'error';
  if (ts === 'HIGH' || ts === 'LOW' || hs === 'HIGH' || hs === 'LOW') return 'alarm';
  return 'ok';
}

export function displayName(sensor) {
  return sensor.name || sensor.device_id || sensor.mac;
}

/** Text order for names: case-insensitive, numbers in natural order ("Room 2" before "Room 10") */
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
export const compareText = (a, b) => collator.compare(a ?? '', b ?? '');
