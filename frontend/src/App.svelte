<script>
  // App shell adapted from the reference monitoring UI: dark sidebar with the
  // main sections, sticky page header with live status and the PHT clock.
  // Below 900px the sidebar becomes a top strip with scrollable tabs.
  import Overview from './components/Overview.svelte';
  import LiveTable from './components/LiveTable.svelte';
  import Locations from './components/Locations.svelte';
  import SensorDetail from './components/SensorDetail.svelte';
  import Export from './components/Export.svelte';
  import Login from './components/Login.svelte';
  import Users from './components/Users.svelte';
  import Settings from './components/Settings.svelte';
  import Account from './components/Account.svelte';
  import { route } from './lib/router.svelte.js';
  import { live, sensors, startLive, stopLive } from './lib/live.svelte.js';
  import { auth, can, loadMe, logout } from './lib/auth.svelte.js';
  import { fmtAgo, fmtShortTime } from './lib/format.js';

  // Pages and the permission each needs (the server checks the same)
  const NAV = [
    { id: 'overview', href: '#/', label: 'Overview', icon: '▦', perm: 'view' },
    { id: 'live', href: '#/live', label: 'Live readings', icon: '≡', perm: 'view' },
    { id: 'locations', href: '#/locations', label: 'Locations', icon: '⌂', perm: 'view' },
    { id: 'export', href: '#/export', label: 'Data export', icon: '⇩', perm: 'export' },
    { id: 'settings', href: '#/settings', label: 'Sensor settings', icon: '⚙', perm: 'sensors.edit' },
    { id: 'users', href: '#/users', label: 'User management', icon: '☺', perm: 'users.manage' },
  ];
  const nav = $derived(NAV.filter((n) => can(n.perm)));
  const allowedHere = $derived(can(NAV.find((n) => n.id === route.name)?.perm ?? 'view'));

  loadMe();

  // Live feed only while signed in. When it drops, check whether the session
  // is still valid (it may have ended on the server).
  $effect(() => {
    if (!auth.user) return;
    startLive(() => loadMe());
    return () => stopLive();
  });

  const PAGES = {
    overview: ['Overview', 'Site summary, location averages and sensors that need attention'],
    live: ['Live readings', 'Every sensor in one table, updated as readings arrive'],
    locations: ['Locations', 'Sensor cards with the last 24 hours of saved readings'],
    sensor: ['Sensor trends', 'Live values and saved history of one sensor'],
    export: ['Data export', 'Saved readings for any period: table, graphs, summary and Excel'],
    settings: ['Sensor settings', 'Device web pages, dashboard visibility and location names'],
    users: ['User management', 'Who can sign in, and what each role may do'],
    account: ['My account', 'Your role and password'],
  };
  const page = $derived(PAGES[route.name] ?? PAGES.overview);
  const current = $derived(route.name === 'sensor' ? 'locations' : route.name);

  // Newest reading from any sensor ("Last data sync" in the reference)
  const lastData = $derived.by(() => {
    let max = 0;
    for (const s of sensors.values()) {
      const t = s.received_at ? Date.parse(s.received_at) : 0;
      if (t > max) max = t;
    }
    return max || null;
  });

  $effect(() => { document.title = `${page[0]} · Temperature & Humidity Monitoring`; });
</script>

{#if !auth.checked}
  <p class="booting" aria-live="polite">Loading…</p>
{:else if !auth.user}
  <Login />
{:else}
<div class="shell">
  <aside class="side no-print">
    <a class="brand" href="#/">
      <img src="/logo.png" alt="DEC" width="40" height="32" />
      <span class="brand-text">
        <span class="b1">Temp<span class="accent">Hum</span></span>
        <span class="b2">Monitoring portal</span>
      </span>
    </a>
    <nav class="nav" aria-label="Main">
      {#each nav as n (n.id)}
        <a href={n.href} aria-current={current === n.id ? 'page' : undefined}>
          <span class="ni" aria-hidden="true">{n.icon}</span>{n.label}
        </a>
      {/each}
    </nav>
    <div class="side-foot">
      <a class="user" href="#/account" aria-current={route.name === 'account' ? 'page' : undefined} title="My account">
        <span class="avatar" aria-hidden="true">{(auth.user.full_name || auth.user.username).slice(0, 1).toUpperCase()}</span>
        <span class="who"><strong>{auth.user.full_name || auth.user.username}</strong><span class="b2">{auth.user.role_label}</span></span>
      </a>
      {#if !auth.user.open}<button class="signout" onclick={logout}>Sign out</button>{/if}
      <span class="conn" class:on={live.connected} role="status">
        <i aria-hidden="true"></i>{live.connected ? 'Live feed connected' : live.everConnected ? 'Reconnecting…' : 'Connecting…'}
      </span>
      <span class="b2">{sensors.size} sensor{sensors.size === 1 ? '' : 's'} · times in PHT</span>
    </div>
    <a class="m-user" href="#/account" title="{auth.user.username}: {auth.user.role_label}" aria-label="My account">
      {(auth.user.full_name || auth.user.username).slice(0, 1).toUpperCase()}</a>
  </aside>

  <div class="main-col">
    <header class="top no-print">
      <div class="title">
        <h1>{page[0]}
          <span class="pill" class:on={live.connected}>{live.connected ? 'LIVE' : 'OFFLINE'}</span>
        </h1>
        <p class="muted">{page[1]}</p>
      </div>
      <div class="sync">
        <span class="muted">Last data</span>
        <strong class="mono" title={lastData ? new Date(lastData).toISOString() : ''}>
          {lastData ? `${fmtShortTime(new Date(lastData))} · ${fmtAgo(lastData / 1000, live.now)}` : '–'}
        </strong>
      </div>
      <div class="sync clock">
        <span class="muted">Philippine time</span>
        <strong class="mono">{fmtShortTime(new Date(live.now))} PHT</strong>
      </div>
    </header>

    <main>
      {#if !allowedHere}
        <div class="panel denied" role="alert">
          <strong>Not available for your role ({auth.user.role_label}).</strong>
          <a href="#/">Back to the overview</a>
        </div>
      {:else if route.name === 'users'}
        <Users />
      {:else if route.name === 'settings'}
        <Settings />
      {:else if route.name === 'account'}
        <Account />
      {:else if route.name === 'sensor'}
        {#key route.id}<SensorDetail id={route.id} />{/key}
      {:else if route.name === 'export'}
        <Export />
      {:else if route.name === 'live'}
        <LiveTable />
      {:else if route.name === 'locations'}
        <Locations />
      {:else}
        <Overview />
      {/if}
    </main>
  </div>
</div>
{/if}

<style>
  .shell {
    display: grid; grid-template-columns: 232px minmax(0, 1fr); min-height: 100vh;
    background: linear-gradient(to right, var(--sidebar) 232px, transparent 232px);
  }

  .side {
    position: sticky; top: 0; height: 100vh;
    display: flex; flex-direction: column;
    background: var(--sidebar); color: #fff;
  }
  .brand {
    display: flex; align-items: center; gap: 10px;
    padding: 18px 16px; border-bottom: 1px solid var(--sidebar-line);
    color: #fff; text-decoration: none;
  }
  .brand img { object-fit: contain; flex: none; background: #fff; border-radius: 6px; padding: 2px 3px; box-sizing: content-box; }
  .brand-text { display: flex; flex-direction: column; min-width: 0; }
  .b1 { font-size: 19px; font-weight: 750; letter-spacing: -.01em; line-height: 1.15; }
  .accent { color: #60a5fa; }
  .b2 { font-size: 11.5px; color: var(--sidebar-muted); }

  .nav { display: flex; flex-direction: column; gap: 3px; padding: 14px 10px; }
  .nav a {
    display: flex; align-items: center; gap: 10px;
    padding: 10px 11px; border-radius: 7px;
    color: var(--sidebar-ink); text-decoration: none; font-size: 13.5px; font-weight: 600; white-space: nowrap;
  }
  .nav a:hover { background: var(--sidebar-2); color: #fff; }
  .nav a[aria-current="page"] { background: var(--accent); color: #fff; }
  .ni { width: 18px; text-align: center; font-size: 14px; opacity: .9; }
  .nav a:focus-visible { outline: 2px solid #93c5fd; outline-offset: 1px; }

  .side-foot {
    margin-top: auto; display: flex; flex-direction: column; gap: 4px;
    padding: 14px 16px; border-top: 1px solid var(--sidebar-line); font-size: 12.5px; color: var(--sidebar-ink);
  }
  .user {
    display: flex; align-items: center; gap: 10px; margin: -6px -8px 2px; padding: 6px 8px; border-radius: 7px;
    color: #fff; text-decoration: none;
  }
  .user:hover, .user[aria-current="page"] { background: var(--sidebar-2); }
  .avatar, .m-user {
    display: grid; place-items: center; flex: none; width: 32px; height: 32px; border-radius: 50%;
    background: var(--accent); color: #fff; font-weight: 700; font-size: 14px; text-decoration: none;
  }
  .who { display: flex; flex-direction: column; min-width: 0; }
  .who strong { font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .signout {
    align-self: flex-start; margin: 0 0 8px; padding: 5px 10px; border-radius: 6px; cursor: pointer;
    border: 1px solid var(--sidebar-line); background: transparent; color: var(--sidebar-ink); font: inherit; font-size: 12px;
  }
  .signout:hover { background: var(--sidebar-2); color: #fff; }
  .m-user { display: none; }
  .booting { margin: 40vh auto 0; text-align: center; color: var(--ink-2); }
  .denied { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
  .conn { display: inline-flex; align-items: center; gap: 7px; }
  .conn i { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
  .conn.on i { background: #22c55e; box-shadow: 0 0 0 3px rgba(34, 197, 94, .25); }

  .top {
    position: sticky; top: 0; z-index: 10;
    display: flex; align-items: center; gap: 24px;
    padding: 14px 24px;
    background: var(--surface); border-bottom: 1px solid var(--border);
  }
  .title { flex: 1; min-width: 0; }
  h1 { margin: 0; font-size: 21px; font-weight: 700; display: flex; align-items: center; gap: 10px; }
  .muted { margin: 2px 0 0; font-size: 11.5px; color: var(--ink-2); }
  .pill {
    font-size: 10px; font-weight: 700; letter-spacing: .05em;
    padding: 3px 7px; border-radius: 5px; border: 1px solid var(--off-line);
    background: var(--off-bg); color: var(--off-fg);
  }
  .pill.on { background: var(--good-bg); color: var(--good-fg); border-color: var(--good-line); }
  .sync { display: flex; flex-direction: column; align-items: flex-end; flex: none; }
  .sync .muted { margin: 0; }
  .sync strong { font-size: 13px; font-weight: 700; }

  main { width: 100%; max-width: 1560px; margin: 0 auto; padding: 20px 24px 40px; box-sizing: border-box; }

  @media (max-width: 900px) {
    .shell { display: block; background: none; }
    .side {
      position: sticky; top: 0; z-index: 20; height: auto;
      flex-direction: row; align-items: center; gap: 4px;
    }
    .brand { padding: 8px 10px; border-bottom: 0; }
    .brand-text, .side-foot { display: none; }
    .m-user { display: grid; margin: 0 10px 0 auto; width: 30px; height: 30px; font-size: 13px; }
    .nav { flex-direction: row; gap: 2px; padding: 6px 6px 6px 0; overflow-x: auto; scrollbar-width: none; }
    .nav a { padding: 8px 10px; font-size: 13px; }
    .ni { display: none; }
    .top { position: static; padding: 10px 14px; gap: 12px; }
    h1 { font-size: 18px; }
    .title .muted, .clock { display: none; }
    main { padding: 12px 12px 32px; }
  }

  @media print {
    .shell { display: block; background: none; }
    .top { position: static; padding: 0 0 8px; border: 0; }
    main { max-width: none; padding: 8px 0 0; }
  }
</style>
