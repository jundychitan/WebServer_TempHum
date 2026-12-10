// REST calls. The session cookie goes with every request automatically; a 401
// means the session ended, and the app returns to the sign-in page.
import { sessionEnded } from './auth.svelte.js';

async function errorText(r) {
  let detail = `${r.status} ${r.statusText}`;
  try {
    const d = (await r.json()).detail;
    // FastAPI validation errors: [{ loc, msg }]
    if (Array.isArray(d)) detail = d.map((e) => `${e.loc?.at(-1) ?? ''}: ${String(e.msg).replace(/^Value error, /, '')}`).join('; ');
    else if (d) detail = typeof d === 'string' ? d : JSON.stringify(d);
  } catch { /* not JSON */ }
  return detail;
}

/** @param {string} url @param {{ method?: string, body?: any, signal?: AbortSignal }} [opts] */
async function request(url, { method = 'GET', body = undefined, signal = undefined } = {}) {
  const r = await fetch(url, {
    method, signal,
    headers: { Accept: 'application/json', ...(body !== undefined && { 'Content-Type': 'application/json' }) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (r.status === 401) sessionEnded();
  if (!r.ok) throw new Error(await errorText(r));
  return r.json();
}

const getJson = (url, signal) => request(url, { signal });

// ---- accounts, users and settings ------------------------------------------
export const changePassword = (current_password, new_password) =>
  request('/api/auth/password', { method: 'POST', body: { current_password, new_password } });
export const fetchUsers = (signal) => getJson('/api/users', signal);
export const createUser = (u) => request('/api/users', { method: 'POST', body: u });
export const updateUser = (id, changes) => request(`/api/users/${id}`, { method: 'PATCH', body: changes });
export const deleteUser = (id) => request(`/api/users/${id}`, { method: 'DELETE' });
export const fetchAudit = (signal) => getJson('/api/audit?limit=100', signal);
export const fetchLocations = (signal) => getJson('/api/locations', signal);
export const fetchAllSensors = (signal) => getJson('/api/sensors?include_disabled=true', signal);
export const setSensorEnabled = (id, enabled) => request(`/api/sensors/${id}/settings`, { method: 'PATCH', body: { enabled } });
export const renameLocation = (id, display_name) => request(`/api/locations/${id}`, { method: 'PATCH', body: { display_name } });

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
  if (r.status === 401) sessionEnded();
  if (!r.ok) throw new Error(await errorText(r));
  const name = /filename="([^"]+)"/.exec(r.headers.get('Content-Disposition') || '')?.[1] || 'temphum.xlsx';
  const url = URL.createObjectURL(await r.blob());
  const a = Object.assign(document.createElement('a'), { href: url, download: name });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
  return name;
}
