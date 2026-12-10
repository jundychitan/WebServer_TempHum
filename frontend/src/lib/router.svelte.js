// Minimal hash router. Hash routes need no server configuration and survive
// a page reload. List pages remember where the user had scrolled to.
//   #/                     overview (KPIs, location cards, events)
//   #/live?state=...       all sensors in one sortable table
//   #/locations[/<name>]   sensor cards with 24 h trends, one tab per location
//   #/sensor/<id>          trends of one sensor
//   #/export?<query>       range extraction
//   #/settings             portal sensor/location settings (admin, manager)
//   #/users                user management (System Admin)
//   #/account              own password

function parse(hash) {
  const [path, query = ''] = hash.replace(/^#/, '').split('?');
  let m = path.match(/^\/sensor\/(\d+)/);
  if (m) return { name: 'sensor', id: Number(m[1]), loc: '', query };
  if (path.startsWith('/export')) return { name: 'export', id: undefined, loc: '', query };
  if (path.startsWith('/live')) return { name: 'live', id: undefined, loc: '', query };
  for (const name of ['settings', 'users', 'account'])
    if (path.startsWith(`/${name}`)) return { name, id: undefined, loc: '', query };
  m = path.match(/^\/locations(?:\/(.+))?/);
  if (m) return { name: 'locations', id: undefined, loc: m[1] ? decodeURIComponent(m[1]) : '', query };
  return { name: 'overview', id: undefined, loc: '', query: '' };
}

export const route = $state(parse(location.hash));

const LIST_PAGES = new Set(['overview', 'live', 'locations']);
const scrollBy = new Map();

addEventListener('hashchange', () => {
  const next = parse(location.hash);
  if (LIST_PAGES.has(route.name)) scrollBy.set(route.name, scrollY);
  const samePage = next.name === route.name && next.id === route.id;
  const restore = LIST_PAGES.has(next.name) && next.name !== route.name ? scrollBy.get(next.name) ?? 0 : 0;
  Object.assign(route, next);
  // Wait for the view to render before scrolling
  if (!samePage) requestAnimationFrame(() => scrollTo({ top: restore }));
});

export const sensorHref = (id) => `#/sensor/${id}`;
export const locationHref = (name) => (name ? `#/locations/${encodeURIComponent(name)}` : '#/locations');
export const liveHref = (state) => (state ? `#/live?state=${state}` : '#/live');

/** Link to the export page with a range and sensors filled in.
 *  @param {{ from?: string, to?: string, sensors?: number[] }} q  from/to as PHT "YYYY-MM-DDTHH:MM" */
export function exportHref(q = {}) {
  const p = new URLSearchParams();
  if (q.from) p.set('from', q.from);
  if (q.to) p.set('to', q.to);
  if (q.sensors?.length) p.set('sensors', q.sensors.join(','));
  const s = p.toString();
  return s ? `#/export?${s}` : '#/export';
}

/** Update the address bar without a navigation (no history entry, no hashchange) */
export function replaceHash(hash) {
  history.replaceState(history.state, '', hash);
  Object.assign(route, parse(hash));
}
