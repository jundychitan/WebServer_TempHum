<script>
  // Sensor cards with 24 h trends. One tab per location (plus "All"), so a
  // site with many sensors opens on a manageable page; the tab is part of the
  // address (#/locations/<name>) and survives a reload.
  import LocationGroup from './LocationGroup.svelte';
  import { sensors, live } from '../lib/live.svelte.js';
  import { displayName, sensorState } from '../lib/status.js';
  import { summarizeLocations } from '../lib/locations.js';
  import { locationHref, route } from '../lib/router.svelte.js';

  const FILTERS = [
    { id: 'all', label: 'All' },
    { id: 'alarm', label: 'Alarms' },
    { id: 'error', label: 'Errors' },
    { id: 'down', label: 'Offline' },
  ];

  let query = $state('');
  let filter = $state('all');

  // Collapsed groups are remembered in this browser
  let collapsed = $state(new Set(JSON.parse(localStorage.getItem('collapsedLocations') || '[]')));
  function toggle(name) {
    const next = new Set(collapsed);
    next.has(name) ? next.delete(name) : next.add(name);
    collapsed = next;
  }
  $effect(() => localStorage.setItem('collapsedLocations', JSON.stringify([...collapsed])));

  const all = $derived([...sensors.values()]);
  // Stable alphabetical order: live updates never make tabs, groups or cards jump
  const locs = $derived(summarizeLocations(all, live.now));
  const tab = $derived(locs.some((l) => l.name === route.loc) ? route.loc : '');

  function matches(s) {
    if (filter !== 'all') {
      const st = sensorState(s, live.now);
      if (filter === 'down' ? st !== 'offline' && st !== 'stale' : st !== filter) return false;
    }
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return [displayName(s), s.mac, s.device_id, s.location, s.ip]
      .some((v) => v && String(v).toLowerCase().includes(q));
  }

  const groups = $derived(locs
    .filter((l) => !tab || l.name === tab)
    .map((l) => ({ ...l, sensors: l.sensors.filter(matches) }))
    .filter((l) => l.sensors.length));

  const total = $derived(tab ? locs.find((l) => l.name === tab)?.sensors.length ?? 0 : all.length);
  const shown = $derived(groups.reduce((n, g) => n + g.sensors.length, 0));
  const filtering = $derived(query.trim() !== '' || filter !== 'all');

  function setAll(open) {
    collapsed = open ? new Set() : new Set(groups.map((g) => g.name));
  }
</script>

<nav class="tabs" aria-label="Locations">
  <a class="tab" href={locationHref('')} aria-current={tab === '' ? 'page' : undefined}>
    All locations <span class="n mono">{all.length}</span></a>
  {#each locs as l (l.name)}
    <a class="tab" href={locationHref(l.name)} aria-current={tab === l.name ? 'page' : undefined}>
      {#if l.counts.alarm}<i class="dot critical" title="Alarm"></i>{:else if l.counts.error}<i class="dot warning" title="Sensor error"></i>{/if}
      {l.name} <span class="n mono">{l.sensors.length}</span></a>
  {/each}
</nav>

<div class="filters" role="search">
  <label class="search">
    <span class="visually-hidden">Search sensors</span>
    <input class="control" type="search" placeholder="Search name, MAC, location or IP" bind:value={query} />
  </label>
  <div class="seg" role="group" aria-label="Show">
    {#each FILTERS as f}
      <button class="btn" aria-pressed={filter === f.id} onclick={() => (filter = f.id)}>{f.label}</button>
    {/each}
  </div>
  <div class="spacer"></div>
  <div class="expand" class:hidden={tab !== ''}>
    <button class="btn" onclick={() => setAll(true)}>Expand all</button>
    <button class="btn" onclick={() => setAll(false)}>Collapse all</button>
  </div>
</div>

{#if filtering}
  <p class="result">Showing {shown} of {total} sensors
    <button class="link" onclick={() => { query = ''; filter = 'all'; }}>Clear filters</button></p>
{/if}

{#if all.length === 0}
  <div class="empty">
    {#if live.everConnected}
      <h2>No sensors yet</h2>
      <p>Point a transmitter's MQTT settings at this server. It appears here within seconds of its first reading.</p>
    {:else}
      <p>Connecting to the live feed…</p>
    {/if}
  </div>
{:else if groups.length === 0}
  <div class="empty"><p>No sensors match these filters.</p></div>
{:else}
  {#each groups as g (g.name)}
    <LocationGroup name={g.name} locationId={g.locationId} sensors={g.sensors}
                   open={tab !== '' || !collapsed.has(g.name)} ontoggle={() => toggle(g.name)} />
  {/each}
{/if}

<style>
  .tabs {
    display: flex; gap: 2px; margin: -4px 0 14px; overflow-x: auto; scrollbar-width: thin;
    border-bottom: 1px solid var(--border);
  }
  .tab {
    display: inline-flex; align-items: center; gap: 6px; flex: none;
    padding: 9px 12px; margin-bottom: -1px; border-bottom: 2px solid transparent;
    color: var(--ink-2); font-weight: 600; font-size: 13.5px; text-decoration: none; white-space: nowrap;
  }
  .tab:hover { color: var(--ink); }
  .tab[aria-current="page"] { color: var(--accent); border-bottom-color: var(--accent); }
  .n { font-size: 11px; padding: 1px 6px; border-radius: 9px; background: var(--surface-2); border: 1px solid var(--border); color: var(--ink-2); }
  .tab[aria-current="page"] .n { color: var(--accent); }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; }
  .dot.critical { background: var(--critical); }
  .dot.warning { background: var(--warning); }
  .hidden { visibility: hidden; }

  .filters { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 14px; }
  .search { flex: 1 1 260px; max-width: 380px; }
  .search input { width: 100%; }
  .seg { display: inline-flex; gap: 4px; flex-wrap: wrap; }
  .expand { display: inline-flex; gap: 8px; }
  .spacer { flex: 1; }

  .result { margin: -4px 0 12px; color: var(--ink-2); font-size: 13px; }
  .link { border: 0; background: none; color: var(--focus); cursor: pointer; padding: 0 0 0 8px; text-decoration: underline; }

  .empty {
    padding: 40px 20px; text-align: center; color: var(--ink-2);
    background: var(--surface); border: 1px dashed var(--axis); border-radius: var(--radius);
  }
  .empty h2 { margin: 0 0 6px; color: var(--ink); font-size: 16px; }
  .empty p { margin: 0; }

  @media (max-width: 760px) {
    .tab { padding: 8px 10px; font-size: 13px; }
    .filters { gap: 6px; }
    .search { flex-basis: 100%; max-width: none; }
    .seg { flex-wrap: nowrap; overflow-x: auto; }
    .spacer, .expand { display: none; }
  }
</style>
