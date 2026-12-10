<script>
  // Sign-in page, in the portal's dark sidebar colours.
  import { auth, login } from '../lib/auth.svelte.js';

  let username = $state('');
  let password = $state('');
  let error = $state('');
  let busy = $state(false);

  async function submit(e) {
    e.preventDefault();
    busy = true; error = '';
    try {
      await login(username.trim(), password);
      password = '';
    } catch (err) {
      error = err.message;
    } finally {
      busy = false;
    }
  }
</script>

<div class="wrap">
  <form class="card" onsubmit={submit}>
    <div class="brand">
      <img src="/logo.png" alt="DEC" width="48" height="38" />
      <div>
        <div class="b1">Temp<span class="accent">Hum</span></div>
        <div class="b2">Monitoring portal</div>
      </div>
    </div>
    <h1>Sign in</h1>
    {#if auth.expired}<p class="note" role="status">Your session ended. Please sign in again.</p>{/if}
    <label>
      <span class="eyebrow">User name</span>
      <input class="control" autocomplete="username" autocapitalize="none" spellcheck="false" required
             bind:value={username} />
    </label>
    <label>
      <span class="eyebrow">Password</span>
      <input class="control" type="password" autocomplete="current-password" required bind:value={password} />
    </label>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    <button class="btn primary" type="submit" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    <p class="help">Accounts are created by a System Admin.</p>
  </form>
</div>

<style>
  .wrap {
    min-height: 100vh; display: grid; place-items: center; padding: 20px; box-sizing: border-box;
    background: var(--sidebar);
  }
  .card {
    width: min(100%, 360px); display: flex; flex-direction: column; gap: 14px;
    padding: 28px 26px; border-radius: 12px; background: var(--surface); border: 1px solid var(--border);
    box-shadow: 0 10px 30px rgba(0, 0, 0, .25);
  }
  .brand { display: flex; align-items: center; gap: 12px; padding-bottom: 14px; border-bottom: 1px solid var(--border); }
  .brand img { object-fit: contain; background: #fff; border-radius: 6px; padding: 2px 3px; box-sizing: content-box; }
  .b1 { font-size: 21px; font-weight: 750; }
  .accent { color: #3b82f6; }
  .b2 { font-size: 12px; color: var(--ink-2); }
  h1 { margin: 0; font-size: 18px; font-weight: 700; }
  label { display: flex; flex-direction: column; gap: 5px; }
  input { width: 100%; box-sizing: border-box; }
  .btn { justify-content: center; height: 38px; font-weight: 700; }
  .err { margin: 0; padding: 8px 10px; border-radius: 7px; font-size: 13px;
         background: var(--crit-bg); color: var(--crit-fg); border: 1px solid var(--crit-line); }
  .note { margin: 0; padding: 8px 10px; border-radius: 7px; font-size: 13px;
          background: var(--warn-bg); color: var(--warn-fg); border: 1px solid var(--warn-line); }
  .help { margin: 0; font-size: 12px; color: var(--ink-2); text-align: center; }
</style>
