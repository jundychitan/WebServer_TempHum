// Minimal hash router: #/ (dashboard), #/sensor/<id> (detail view) and
// #/export?<query> (range extraction). Hash routes need no server
// configuration and survive a page reload. Returning to the dashboard
// restores where the user had scrolled to.

function parse(hash) {
  const m = hash.match(/^#\/sensor\/(\d+)/);
  if (m) return { name: 'sensor', id: Number(m[1]), query: '' };
  if (hash.startsWith('#/export')) return { name: 'export', id: undefined, query: hash.split('?')[1] ?? '' };
  return { name: 'dashboard', id: undefined, query: '' };
}

export const route = $state(parse(location.hash));
let dashboardScroll = 0;

addEventListener('hashchange', () => {
  const next = parse(location.hash);
  if (route.name === 'dashboard' && next.name !== 'dashboard') dashboardScroll = scrollY;
  const backToDashboard = next.name === 'dashboard' && route.name !== 'dashboard';
  const sameView = next.name === route.name && next.id === route.id;
  Object.assign(route, next);
  // Wait for the view to render before scrolling
  if (!sameView) requestAnimationFrame(() => scrollTo({ top: backToDashboard ? dashboardScroll : 0 }));
});

export const sensorHref = (id) => `#/sensor/${id}`;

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
