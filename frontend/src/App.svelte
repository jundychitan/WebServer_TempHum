<script>
  import Dashboard from './components/Dashboard.svelte';
  import SensorDetail from './components/SensorDetail.svelte';
  import Export from './components/Export.svelte';
  import { route } from './lib/router.svelte.js';
  import { live } from './lib/live.svelte.js';
  import { fmtShortTime } from './lib/format.js';
</script>

<header class="bar">
  <a class="brand" href="#/">
    <img src="/logo.png" alt="DEC" width="40" height="32" />
    <span>Temperature &amp; Humidity Monitoring</span>
  </a>
  <nav class="nav" aria-label="Main">
    <a href="#/" aria-current={route.name !== 'export' ? 'page' : undefined}>Dashboard</a>
    <a href="#/export" aria-current={route.name === 'export' ? 'page' : undefined}>Data export</a>
  </nav>
  <div class="status">
    <span class="live" class:on={live.connected} role="status">
      <i aria-hidden="true"></i>{live.connected ? 'Live' : live.everConnected ? 'Reconnecting…' : 'Connecting…'}
    </span>
    <span class="clock num" title="Philippine time">{fmtShortTime(new Date(live.now))} PHT</span>
  </div>
</header>

<main>
  {#if route.name === 'sensor'}
    {#key route.id}<SensorDetail id={route.id} />{/key}
  {:else if route.name === 'export'}
    <Export />
  {:else}
    <Dashboard />
  {/if}
</main>

<style>
  .bar {
    position: sticky; top: 0; z-index: 10;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 8px 20px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }
  .brand { display: flex; align-items: center; gap: 10px; text-decoration: none; font-weight: 650; font-size: 16px; min-width: 0; }
  .brand img { object-fit: contain; flex: none; background: #fff; border-radius: 6px; padding: 2px 3px; box-sizing: content-box; }
  .brand span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nav { display: flex; gap: 4px; margin-right: auto; margin-left: 12px; }
  .nav a {
    padding: 6px 10px; border-radius: 8px; text-decoration: none; color: var(--ink-2); font-weight: 600; font-size: 13.5px;
    white-space: nowrap;
  }
  .nav a:hover { background: var(--hover); color: var(--ink); }
  .nav a[aria-current="page"] { color: var(--ink); background: var(--surface-2); }
  .status { display: flex; align-items: center; gap: 14px; font-size: 13px; color: var(--ink-2); flex: none; }
  .live { display: inline-flex; align-items: center; gap: 6px; }
  .live i { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
  .live.on i { background: var(--good); box-shadow: 0 0 0 3px color-mix(in srgb, var(--good) 25%, transparent); }
  main { max-width: 1480px; margin: 0 auto; padding: 18px 20px 40px; }

  @media (max-width: 760px) {
    .bar { padding: 8px 12px; }
    .brand { font-size: 14px; }
    .brand span { display: none; }
    .nav { margin-left: 4px; }
    .nav a { padding: 6px 8px; }
    .clock { display: none; }
    main { padding: 12px 12px 32px; }
  }
</style>
