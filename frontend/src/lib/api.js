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
