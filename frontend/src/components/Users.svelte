<script>
  // User management (System Admin only): add users, set roles, reset
  // passwords, deactivate or delete, and the recent audit trail.
  import StatusBadge from './StatusBadge.svelte';
  import { auth } from '../lib/auth.svelte.js';
  import { createUser, deleteUser, fetchAudit, fetchUsers, updateUser } from '../lib/api.js';
  import { fmtAgo, fmtDateTime } from '../lib/format.js';
  import { live } from '../lib/live.svelte.js';

  const ROLES = [
    { id: 'admin', label: 'System Admin', does: 'Everything: users and roles, sensor settings, data and reports' },
    { id: 'manager', label: 'Facilities Manager', does: 'Data, reports and sensor settings; no user management' },
    { id: 'engineer', label: 'Engineer', does: 'Read-only: data and reports; no settings' },
  ];
  const roleLabel = (id) => ROLES.find((r) => r.id === id)?.label ?? id;
  const ACTIONS = {
    login: 'Signed in', 'login.failed': 'Failed sign-in', 'user.create': 'Added user', 'user.update': 'Changed user',
    'user.delete': 'Deleted user', 'password.change': 'Changed own password', 'sensor.update': 'Changed sensor',
    'location.update': 'Renamed location', 'password.reset.cli': 'Password reset (server shell)',
    'user.create.cli': 'Added admin (server shell)',
  };

  let users = $state([]);
  let audit = $state([]);
  let loadError = $state('');
  let msg = $state('');
  let msgError = $state(false);
  let form = $state({ username: '', full_name: '', role: 'engineer', password: '' });
  let adding = $state(false);
  let resetFor = $state(/** @type {number|null} */ (null));
  let resetPw = $state('');
  let showAudit = $state(false);

  async function load() {
    try {
      [users, audit] = await Promise.all([fetchUsers(), fetchAudit()]);
      loadError = '';
    } catch (e) { loadError = e.message; }
  }
  $effect(() => { load(); });

  function say(text, isError = false) { msg = text; msgError = isError; }

  /** Random password without look-alike characters, to read out or send */
  function generate() {
    const chars = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789';
    const bytes = crypto.getRandomValues(new Uint8Array(14));
    return Array.from(bytes, (b) => chars[b % chars.length]).join('');
  }

  async function add(e) {
    e.preventDefault();
    adding = true;
    try {
      const u = await createUser({ ...form, username: form.username.trim() });
      say(`Added ${u.username} (${u.role_label}). Give them the password; they can change it under My account.`);
      form = { username: '', full_name: '', role: 'engineer', password: '' };
      await load();
    } catch (err) { say(`Could not add the user: ${err.message}`, true); }
    finally { adding = false; }
  }

  async function change(u, changes, done) {
    try {
      await updateUser(u.id, changes);
      say(done);
      await load();
    } catch (err) { say(err.message, true); await load(); }
  }

  async function remove(u) {
    if (!confirm(`Delete ${u.username}? They are signed out at once. Their entries in the audit trail stay.`)) return;
    try {
      await deleteUser(u.id);
      say(`Deleted ${u.username}.`);
      await load();
    } catch (err) { say(err.message, true); }
  }

  async function reset(e, u) {
    e.preventDefault();
    await change(u, { password: resetPw }, `New password set for ${u.username}; their other sessions were signed out.`);
    resetFor = null; resetPw = '';
  }

  function detailText(a) {
    if (!a.detail) return '';
    return Object.entries(a.detail).map(([k, v]) =>
      k === 'role' ? `role ${roleLabel(v)}` : k === 'enabled' ? (v ? 'shown on dashboard' : 'hidden') :
      k === 'active' ? (v ? 'activated' : 'deactivated') : `${k.replace('_', ' ')} ${v ?? '(cleared)'}`).join(', ');
  }
</script>

<div class="roles">
  {#each ROLES as r (r.id)}
    <div class="panel role"><span class="eyebrow">{r.label}</span><span>{r.does}</span>
      <b class="mono">{users.filter((u) => u.role === r.id && u.active).length}</b></div>
  {/each}
</div>

{#if msg}<p class="msg" class:error={msgError} role={msgError ? 'alert' : 'status'}>{msg}</p>{/if}
{#if loadError}<p class="msg error" role="alert">Could not load users: {loadError}</p>{/if}

<div class="layout">
  <section class="panel tablewrap" aria-labelledby="users-h">
    <h2 id="users-h">Users <span class="count mono">{users.length}</span></h2>
    <table class="data">
      <thead><tr><th>User</th><th>Role</th><th>Status</th><th>Last sign-in</th><th class="right">Actions</th></tr></thead>
      <tbody>
        {#each users as u (u.id)}
          {@const self = u.id === auth.user?.id}
          <tr class:inactive={!u.active}>
            <td><strong>{u.username}</strong>{#if self}<span class="you">you</span>{/if}
              {#if u.full_name}<span class="sub">{u.full_name}</span>{/if}</td>
            <td>
              <label class="visually-hidden" for="role-{u.id}">Role of {u.username}</label>
              <select id="role-{u.id}" class="control small" value={u.role} disabled={self}
                      title={self ? 'You cannot change your own role' : ''}
                      onchange={(e) => change(u, { role: e.currentTarget.value }, `${u.username} is now ${roleLabel(e.currentTarget.value)}.`)}>
                {#each ROLES as r}<option value={r.id}>{r.label}</option>{/each}
              </select>
            </td>
            <td>{#if u.active}<StatusBadge compact info={{ label: 'Active', icon: '✓', tone: 'good' }} />
                {:else}<StatusBadge compact info={{ label: 'Deactivated', icon: '○', tone: 'muted' }} />{/if}</td>
            <td class="muted" title={u.last_login ? `${fmtDateTime(u.last_login)} PHT` : ''}>
              {u.last_login ? fmtAgo(u.last_login, live.now) : 'Never'}</td>
            <td class="right"><div class="actions">
              <button class="btn small" onclick={() => { resetFor = resetFor === u.id ? null : u.id; resetPw = generate(); }}>Reset password</button>
              {#if !self}
                <button class="btn small" onclick={() => change(u, { active: !u.active }, `${u.username} ${u.active ? 'deactivated and signed out' : 'activated'}.`)}>
                  {u.active ? 'Deactivate' : 'Activate'}</button>
                <button class="btn small danger" onclick={() => remove(u)}>Delete</button>
              {/if}
            </div></td>
          </tr>
          {#if resetFor === u.id}
            <tr class="resetrow"><td colspan="5">
              <form class="inline" onsubmit={(e) => reset(e, u)}>
                <label>New password for {u.username}
                  <input class="control mono" minlength="8" maxlength="128" required bind:value={resetPw} /></label>
                <button type="button" class="btn small" onclick={() => (resetPw = generate())}>Generate</button>
                <button class="btn small primary">Set password</button>
                <button type="button" class="btn small" onclick={() => (resetFor = null)}>Cancel</button>
              </form>
            </td></tr>
          {/if}
        {/each}
      </tbody>
    </table>
  </section>

  <form class="panel add" onsubmit={add} aria-labelledby="add-h">
    <h2 id="add-h">Add a user</h2>
    <label><span class="eyebrow">User name</span>
      <input class="control" required minlength="3" maxlength="32" pattern={'[A-Za-z0-9][A-Za-z0-9._@\\-]{2,31}'}
             autocapitalize="none" spellcheck="false" autocomplete="off" bind:value={form.username}
             title="3-32 characters: letters, digits and . _ @ -" /></label>
    <label><span class="eyebrow">Full name (optional)</span>
      <input class="control" maxlength="80" autocomplete="off" bind:value={form.full_name} /></label>
    <label><span class="eyebrow">Role</span>
      <select class="control" bind:value={form.role}>
        {#each ROLES as r}<option value={r.id}>{r.label}</option>{/each}
      </select></label>
    <p class="hint">{ROLES.find((r) => r.id === form.role)?.does}</p>
    <label><span class="eyebrow">Initial password (8+ characters)</span>
      <span class="pw"><input class="control mono" required minlength="8" maxlength="128" autocomplete="new-password"
             bind:value={form.password} />
        <button type="button" class="btn small" onclick={() => (form.password = generate())}>Generate</button></span></label>
    <button class="btn primary" disabled={adding}>{adding ? 'Adding…' : 'Add user'}</button>
  </form>
</div>

<section class="panel tablewrap audit" aria-labelledby="audit-h">
  <h2 id="audit-h">
    <button class="link" aria-expanded={showAudit} onclick={() => (showAudit = !showAudit)}>
      {showAudit ? '▾' : '▸'} Recent changes and sign-ins</button>
  </h2>
  {#if showAudit}
    <table class="data">
      <thead><tr><th>Time (PHT)</th><th>By</th><th>Action</th><th>Subject</th><th>Details</th></tr></thead>
      <tbody>
        {#each audit as a, i (i)}
          <tr class:warn={a.action === 'login.failed'}>
            <td class="mono small">{fmtDateTime(a.ts)}</td><td>{a.username ?? '–'}</td>
            <td>{ACTIONS[a.action] ?? a.action}</td><td>{a.target ?? ''}</td><td class="muted">{detailText(a)}</td>
          </tr>
        {:else}
          <tr><td colspan="5" class="muted">Nothing yet.</td></tr>
        {/each}
      </tbody>
    </table>
  {/if}
</section>

<style>
  .roles { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-bottom: 16px; }
  .role { display: grid; grid-template-columns: 1fr auto; gap: 4px 10px; align-items: center; font-size: 13px; color: var(--ink-2); }
  .role .eyebrow { grid-column: 1; color: var(--ink); }
  .role span:not(.eyebrow) { grid-column: 1; }
  .role b { grid-column: 2; grid-row: 1 / 3; font-size: 24px; color: var(--ink); }

  .layout { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 16px; align-items: start; }
  h2 { margin: 0 0 10px; font-size: 15px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .count { font-size: 11px; padding: 1px 7px; border-radius: 9px; background: var(--surface-2); border: 1px solid var(--border); color: var(--ink-2); }
  .tablewrap { padding: 14px 0 0; overflow-x: auto; }
  .tablewrap h2 { padding: 0 16px; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 8px 12px; text-align: left; border-bottom: 1px solid var(--grid); white-space: nowrap; vertical-align: middle; }
  th:first-child, td:first-child { padding-left: 16px; }
  .right { text-align: right; }
  .sub { display: block; font-size: 12px; color: var(--ink-2); }
  .you { margin-left: 6px; font-size: 10.5px; padding: 0 5px; border-radius: 5px; background: var(--surface-2); border: 1px solid var(--border); color: var(--ink-2); }
  .inactive td { color: var(--ink-2); }
  .muted { color: var(--ink-2); }
  .small { font-size: 12px; }
  .actions { display: flex; gap: 6px; justify-content: flex-end; }
  .btn.small { height: 28px; padding: 0 9px; font-size: 12px; }
  .control.small { height: 30px; font-size: 13px; }
  .btn.danger { color: var(--crit-fg); border-color: var(--crit-line); }
  .btn.danger:hover { background: var(--crit-bg); }
  .resetrow td { background: var(--surface-2); }
  .inline { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 8px; }
  .inline label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--ink-2); }

  .add { display: flex; flex-direction: column; gap: 10px; }
  .add label { display: flex; flex-direction: column; gap: 4px; }
  .add input, .add select { width: 100%; box-sizing: border-box; }
  .pw { display: flex; gap: 6px; }
  .pw input { flex: 1; min-width: 0; }
  .hint { margin: -4px 0 0; font-size: 12px; color: var(--ink-2); }
  .add .btn.primary { justify-content: center; }

  .msg { margin: 0 0 12px; padding: 8px 12px; border-radius: 8px; font-size: 13px;
         background: var(--good-bg); color: var(--good-fg); border: 1px solid var(--good-line); }
  .msg.error { background: var(--crit-bg); color: var(--crit-fg); border-color: var(--crit-line); }

  .audit { margin-top: 16px; padding-bottom: 6px; }
  .link { all: unset; cursor: pointer; font: inherit; }
  .link:focus-visible { outline: 2px solid var(--focus); }
  tr.warn td { color: var(--warn-fg); }

  @media (max-width: 1000px) {
    .layout { grid-template-columns: 1fr; }
    .roles { grid-template-columns: 1fr; gap: 8px; }
  }
</style>
