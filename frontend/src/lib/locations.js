// Per-location roll-up of the live data, shared by the overview cards, the
// location tabs and the live table.
import { compareText, displayName, sensorState } from './status.js';

export const UNASSIGNED = 'Unassigned';
export const locName = (s) => s.location || UNASSIGNED;

/** Severity order for "needs attention" lists: worst first */
export const STATE_RANK = { alarm: 0, error: 1, offline: 2, stale: 3, ok: 4 };

const mean = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);

/**
 * @param {any[]} list  live sensor objects
 * @returns {{ name: string, locationId: number|null, sensors: any[], counts: Record<string, number>,
 *             online: number, avgT: number|null, avgH: number|null }[]}  alphabetical
 */
export function summarizeLocations(list, now = Date.now()) {
  const byLoc = new Map();
  for (const s of list) {
    const name = locName(s);
    if (!byLoc.has(name)) byLoc.set(name, []);
    byLoc.get(name).push(s);
  }
  return [...byLoc.entries()]
    .sort(([a], [b]) => compareText(a, b))
    .map(([name, sensors]) => {
      const counts = { ok: 0, alarm: 0, error: 0, offline: 0, stale: 0 };
      const temps = [], hums = [];
      for (const s of sensors) {
        const st = sensorState(s, now);
        counts[st]++;
        // Averages use current readings only: no offline, stale or failed values
        if (st === 'ok' || st === 'alarm') {
          if (s.temperature != null && s.temperature_status !== 'SENSOR_ERROR') temps.push(s.temperature);
          if (s.humidity != null && s.humidity_status !== 'SENSOR_ERROR') hums.push(s.humidity);
        }
      }
      return {
        name,
        locationId: sensors.find((s) => s.location_id != null)?.location_id ?? null,
        sensors: sensors.sort((a, b) => compareText(displayName(a), displayName(b))),
        counts,
        online: counts.ok + counts.alarm + counts.error,
        avgT: mean(temps),
        avgH: mean(hums),
      };
    });
}
