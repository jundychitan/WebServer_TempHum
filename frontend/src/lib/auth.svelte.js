// Signed-in user and what their role allows. The server enforces every
// permission; the UI only hides what the role cannot use.
export const auth = $state({
  /** @type {null | { id: number|null, username: string, full_name: string|null, role: string, role_label: string, permissions: string[], open: boolean }} */
  user: null,
  checked: false,       // first /api/auth/me answered
  expired: false,       // signed out by the server (session ended)
});

export const can = (permission) => !!auth.user?.permissions.includes(permission);

export async function loadMe() {
  try {
    const r = await fetch('/api/auth/me', { headers: { Accept: 'application/json' } });
    const next = r.ok ? await r.json() : null;
    // Keep the same object when nothing changed, so the live feed is not restarted
    if (JSON.stringify(next) !== JSON.stringify(auth.user)) {
      if (!next && auth.user && !auth.user.open) auth.expired = true;
      auth.user = next;
    }
  } catch {
    // Network error: keep the current state; the live feed retries
  }
  auth.checked = true;
}

export async function login(username, password) {
  const r = await fetch('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Sign-in failed');
  auth.user = body;
  auth.expired = false;
}

export async function logout() {
  await fetch('/api/auth/logout', { method: 'POST' }).catch(() => {});
  auth.user = null;
  location.hash = '#/';
}

/** Called when any API request answers 401: the session ended on the server */
export function sessionEnded() {
  if (auth.user && !auth.user.open) {
    auth.user = null;
    auth.expired = true;
  }
}
