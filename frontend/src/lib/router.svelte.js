// Minimal hash router: #/ (dashboard) and #/sensor/<id> (detail view).
// Hash routes need no server configuration and survive a page reload.
// Returning to the dashboard restores where the user had scrolled to.

function parse(hash) {
  const m = hash.match(/^#\/sensor\/(\d+)/);
  return m ? { name: 'sensor', id: Number(m[1]) } : { name: 'dashboard', id: undefined };
}

export const route = $state(parse(location.hash));
let dashboardScroll = 0;

addEventListener('hashchange', () => {
  const next = parse(location.hash);
  if (route.name === 'dashboard' && next.name === 'sensor') dashboardScroll = scrollY;
  const backToDashboard = next.name === 'dashboard' && route.name !== 'dashboard';
  Object.assign(route, next);
  // Wait for the view to render before scrolling
  requestAnimationFrame(() => scrollTo({ top: backToDashboard ? dashboardScroll : 0 }));
});

export const sensorHref = (id) => `#/sensor/${id}`;
