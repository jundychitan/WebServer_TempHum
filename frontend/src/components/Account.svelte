<script>
  // Own account: role and password change.
  import { auth, logout } from '../lib/auth.svelte.js';
  import { changePassword } from '../lib/api.js';

  let current = $state('');
  let next = $state('');
  let again = $state('');
  let msg = $state('');
  let error = $state(false);
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    if (next !== again) { msg = 'The two new passwords differ.'; error = true; return; }
    busy = true;
    try {
      await changePassword(current, next);
      msg = 'Password changed. Your other signed-in browsers were signed out.'; error = false;
      current = next = again = '';
    } catch (err) { msg = err.message; error = true; }
    finally { busy = false; }
  }
</script>

<div class="grid">
  <section class="panel">
    <h2>My account</h2>
    <dl>
      <dt class="eyebrow">User name</dt><dd>{auth.user?.username}</dd>
      {#if auth.user?.full_name}<dt class="eyebrow">Name</dt><dd>{auth.user.full_name}</dd>{/if}
      <dt class="eyebrow">Role</dt><dd>{auth.user?.role_label}</dd>
    </dl>
    <p class="muted">Roles are assigned by a System Admin.</p>
    {#if !auth.user?.open}<button class="btn signout" onclick={logout}>Sign out</button>{/if}
  </section>

  {#if auth.user?.open}
    <section class="panel"><p>The portal runs without sign-in (no users exist and no PORTAL_PASSWORD is set).
      Add a System Admin under Users to turn sign-in on.</p></section>
  {:else}
    <form class="panel" onsubmit={submit}>
      <h2>Change password</h2>
      <label><span class="eyebrow">Current password</span>
        <input class="control" type="password" autocomplete="current-password" required bind:value={current} /></label>
      <label><span class="eyebrow">New password (8+ characters)</span>
        <input class="control" type="password" autocomplete="new-password" minlength="8" maxlength="128" required bind:value={next} /></label>
      <label><span class="eyebrow">New password again</span>
        <input class="control" type="password" autocomplete="new-password" minlength="8" maxlength="128" required bind:value={again} /></label>
      {#if msg}<p class="msg" class:error role={error ? 'alert' : 'status'}>{msg}</p>{/if}
      <button class="btn primary" disabled={busy}>{busy ? 'Saving…' : 'Change password'}</button>
    </form>
  {/if}
</div>

<style>
  .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 320px), 420px)); gap: 16px; align-items: start; }
  h2 { margin: 0 0 12px; font-size: 15px; font-weight: 700; }
  dl { display: grid; grid-template-columns: auto 1fr; gap: 8px 16px; margin: 0; align-items: baseline; }
  dd { margin: 0; font-weight: 600; }
  .muted { color: var(--ink-2); font-size: 12.5px; margin: 12px 0 0; }
  form { display: flex; flex-direction: column; gap: 12px; }
  label { display: flex; flex-direction: column; gap: 4px; }
  input { width: 100%; box-sizing: border-box; }
  .btn { justify-content: center; }
  .signout { margin-top: 14px; }
  .msg { margin: 0; padding: 8px 12px; border-radius: 8px; font-size: 13px;
         background: var(--good-bg); color: var(--good-fg); border: 1px solid var(--good-line); }
  .msg.error { background: var(--crit-bg); color: var(--crit-fg); border-color: var(--crit-line); }
</style>
