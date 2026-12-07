<script>
  import Dashboard from './components/Dashboard.svelte';
  import SensorDetail from './components/SensorDetail.svelte';
  import { route } from './lib/router.svelte.js';
  import { live } from './lib/live.svelte.js';
  import { fmtTime } from './lib/format.js';
</script>

<header class="bar">
  <a class="brand" href="#/">
    <img src="/logo.png" alt="DEC" width="40" height="32" />
    <span>Temperature &amp; Humidity Monitoring</span>
  </a>
  <div class="status">
    <span class="live" class:on={live.connected} role="status">
      <i aria-hidden="true"></i>{live.connected ? 'Live' : live.everConnected ? 'Reconnecting…' : 'Connecting…'}
    </span>
    <span class="clock num" title="Philippine time">{fmtTime(live.now)} PHT</span>
  </div>
</header>

<main>
  {#if route.name === 'sensor'}
    {#key route.id}<SensorDetail id={route.id} />{/key}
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
  .status { display: flex; align-items: center; gap: 14px; font-size: 13px; color: var(--ink-2); flex: none; }
  .live { display: inline-flex; align-items: center; gap: 6px; }
  .live i { width: 8px; height: 8px; border-radius: 50%; background: var(--muted); }
  .live.on i { background: var(--good); box-shadow: 0 0 0 3px color-mix(in srgb, var(--good) 25%, transparent); }
  main { max-width: 1480px; margin: 0 auto; padding: 18px 20px 40px; }

  @media (max-width: 760px) {
    .bar { padding: 8px 12px; }
    .brand { font-size: 14px; }
    .clock { display: none; }
    main { padding: 12px 12px 32px; }
  }
</style>
