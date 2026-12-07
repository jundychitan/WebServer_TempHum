// REST calls. The browser sends the portal login (HTTP Basic) automatically.

async function getJson(url, signal) {
  const r = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try { detail = (await r.json()).detail || detail; } catch { /* not JSON */ }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail));
  }
  return r.json();
}

export const fetchSparklines = (locationId, signal) =>
  getJson(`/api/locations/${locationId}/sparklines?hours=24&bucket_min=15`, signal);

export const fetchSensor = (id, signal) => getJson(`/api/sensors/${id}`, signal);

/** History for one sensor; from/to are Date objects. */
export function fetchHistory(id, from, to, signal) {
  const q = new URLSearchParams({ from: from.toISOString(), to: to.toISOString() });
  return getJson(`/api/sensors/${id}/history?${q}`, signal);
}

export const fetchSensors = (signal) => getJson('/api/sensors', signal);

/**
 * @typedef {{ from: string, to: string, sensors: number[], interval: number, sim: boolean }} RangeQuery
 * from/to are PHT wall-clock "YYYY-MM-DDTHH:MM" (the API reads times without an
 * offset as PHT); sensors empty = all; interval 0 = every reading.
 */
function rangeParams(/** @type {RangeQuery} */ q) {
  const p = new URLSearchParams({ from: q.from, to: q.to });
  for (const id of q.sensors) p.append('sensor_id', String(id));
  if (!q.sim) p.set('include_simulated', 'false');
  return p;
}

function tableParams(q, { sort, order }) {
  const p = rangeParams(q);
  if (q.interval) p.set('interval', String(q.interval));
  p.set('sort', sort);
  p.set('order', order);
  return p;
}

export function fetchReadings(q, { sort, order, page, pageSize }, signal) {
  const p = tableParams(q, { sort, order });
  p.set('page', String(page));
  p.set('page_size', String(pageSize));
  return getJson(`/api/readings?${p}`, signal);
}

export const fetchSummary = (q, signal) => getJson(`/api/readings/summary?${rangeParams(q)}`, signal);

export const fetchCompare = (q, signal) => getJson(`/api/compare?${rangeParams(q)}`, signal);

/** Build the Excel file on the server and save it in the browser. */
export async function downloadExport(q, { sort, order }) {
  const r = await fetch(`/api/export.xlsx?${tableParams(q, { sort, order })}`);
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try { detail = (await r.json()).detail || detail; } catch { /* not JSON */ }
    throw new Error(detail);
  }
  const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || 'temphum.xlsx';
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return name;
}
