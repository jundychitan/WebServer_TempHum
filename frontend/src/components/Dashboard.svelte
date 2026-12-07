<script>
  // Main panel: summary figures, one filter row, sensors grouped by location.
  import LocationGroup from './LocationGroup.svelte';
  import { sensors, live } from '../lib/live.svelte.js';
  import { displayName, sensorState } from '../lib/status.js';

  const FILTERS = [
    { id: 'all', label: 'All' },
    { id: 'alarm', label: 'Alarms' },
    { id: 'error', label: 'Errors' },
    { id: 'down', label: 'Offline' },
  ];

  let query = $state('');
  let locFilter = $state('');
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

  const summary = $derived.by(() => {
    const c = { total: all.length, ok: 0, alarm: 0, error: 0, down: 0 };
    for (const s of all) {
      const st = sensorState(s, live.now);
      if (st === 'offline' || st === 'stale') c.down++;
      else c[st]++;
    }
    return c;
  });

  const locations = $derived([...new Set(all.map((s) => s.location || 'Unassigned'))]
    .sort((a, b) => a.localeCompare(b)));

  function matches(s) {
    if (locFilter && (s.location || 'Unassigned') !== locFilter) return false;
    if (filter !== 'all') {
      const st = sensorState(s, live.now);
      if (filter === 'down' ? st !== 'offline' && st !== 'stale' : st !== filter) return false;
    }
    const q = query.trim().toLowerCase();
    if (!q) return true;
    return [displayName(s), s.mac, s.device_id, s.location, s.ip]
      .some((v) => v && String(v).toLowerCase().includes(q));
  }

  // Stable alphabetical order: live updates never make groups or cards jump
  const groups = $derived.by(() => {
    const byLoc = new Map();
    for (const s of all) {
      if (!matches(s)) continue;
      const loc = s.location || 'Unassigned';
      if (!byLoc.has(loc)) byLoc.set(loc, []);
      byLoc.get(loc).push(s);
    }
    return [...byLoc.entries()]
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([name, list]) => ({
        name,
        locationId: list.find((s) => s.location_id != null)?.location_id ?? null,
        sensors: list.sort((a, b) => displayName(a).localeCompare(displayName(b))),
      }));
  });

  const shown = $derived(groups.reduce((n, g) => n + g.sensors.length, 0));
  const filtering = $derived(query.trim() !== '' || locFilter !== '' || filter !== 'all');

  function setAll(open) {
    collapsed = open ? new Set() : new Set(groups.map((g) => g.name));
  }
</script>

<section class="summary" aria-label="Summary">
  <div class="tile"><span class="t-label">Sensors</span><span class="t-value">{summary.total}</span></div>
  <div class="tile"><span class="t-label"><i class="dot good"></i>Normal</span><span class="t-value">{summary.ok}</span></div>
  <div class="tile"><span class="t-label"><i class="dot critical"></i>Alarms</span><span class="t-value">{summary.alarm}</span></div>
  <div class="tile"><span class="t-label"><i class="dot warning"></i>Errors</span><span class="t-value">{summary.error}</span></div>
  <div class="tile" title="Offline, or no reading for 3 read intervals"><span class="t-label"><i class="dot muted"></i>Offline</span><span class="t-value">{summary.down}</span></div>
</section>

<div class="filters" role="search">
  <label class="search">
    <span class="visually-hidden">Search sensors</span>
    <input class="control" type="search" placeholder="Search name, MAC, location or IP" bind:value={query} />
  </label>
  <label>
    <span class="visually-hidden">Location</span>
    <select class="control" bind:value={locFilter}>
      <option value="">All locations ({locations.length})</option>
      {#each locations as loc}<option value={loc}>{loc}</option>{/each}
    </select>
  </label>
  <div class="seg" role="group" aria-label="Show">
    {#each FILTERS as f}
      <button class="btn" aria-pressed={filter === f.id} onclick={() => (filter = f.id)}>{f.label}</button>
    {/each}
  </div>
  <div class="spacer"></div>
  <div class="expand">
    <button class="btn" onclick={() => setAll(true)}>Expand all</button>
    <button class="btn" onclick={() => setAll(false)}>Collapse all</button>
  </div>
</div>

{#if filtering}
  <p class="result">Showing {shown} of {all.length} sensors
    <button class="link" onclick={() => { query = ''; locFilter = ''; filter = 'all'; }}>Clear filters</button></p>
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
                   open={!collapsed.has(g.name)} ontoggle={() => toggle(g.name)} />
  {/each}
{/if}

<style>
  .summary {
    display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 12px;
    margin-bottom: 16px;
  }
  .tile {
    display: flex; flex-direction: column; gap: 2px;
    padding: 12px 14px;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  }
  .t-label { font-size: 12.5px; color: var(--ink-2); display: flex; align-items: center; gap: 6px; }
  .t-value { font-size: 26px; font-weight: 600; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; }
  .dot.good { background: var(--good); }
  .dot.critical { background: var(--critical); }
  .dot.warning { background: var(--warning); }
  .dot.muted { background: var(--muted); }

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
    /* One compact strip of five figures, so sensors start on the first screen */
    .summary { gap: 6px; margin-bottom: 12px; }
    .tile { padding: 8px 6px; align-items: center; gap: 0; }
    .t-label { font-size: 11px; gap: 4px; white-space: nowrap; }
    .t-value { font-size: 20px; order: -1; }
    .filters { gap: 6px; }
    .search { flex-basis: 100%; max-width: none; }
    .filters label:not(.search) { flex: 1; }
    .filters select { width: 100%; }
    .seg { flex-wrap: nowrap; overflow-x: auto; }
    .spacer, .expand { display: none; }
  }
</style>
