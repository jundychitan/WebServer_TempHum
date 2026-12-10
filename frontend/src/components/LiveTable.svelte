<script>
  // Every sensor in one sortable, filterable table (the reference's "Live
  // monitoring" view, scaled for many sensors). Rows update in place as
  // readings arrive; the sort order only changes when the user re-sorts or
  // the sort column is a live value.
  import StatusBadge from './StatusBadge.svelte';
  import DeviceLink from './DeviceLink.svelte';
  import { sensors, live } from '../lib/live.svelte.js';
  import { STATE_INFO, VALUE_STATUS, compareText, displayName, sensorState } from '../lib/status.js';
  import { STATE_RANK, locName } from '../lib/locations.js';
  import { fmtAgo, fmtValue } from '../lib/format.js';
  import { liveHref, replaceHash, route, sensorHref } from '../lib/router.svelte.js';

  const FILTERS = [
    { id: '', label: 'All' },
    { id: 'attention', label: 'Needs attention' },
    { id: 'alarm', label: 'Alarms' },
    { id: 'error', label: 'Errors' },
    { id: 'down', label: 'Offline' },
    { id: 'ok', label: 'Normal' },
  ];
  const COLUMNS = [
    { id: 'name', label: 'Sensor' },
    { id: 'location', label: 'Location' },
    { id: 'temperature', label: 'Temp °C', num: true },
    { id: 'humidity', label: 'Humidity %RH', num: true },
    { id: 'state', label: 'Status' },
    { id: 'updated', label: 'Updated', num: true },
    { id: 'ip', label: 'IP address' },
    { id: 'mac', label: 'MAC' },
  ];

  const filter = $derived(new URLSearchParams(route.query).get('state') ?? '');
  let query = $state('');
  let locFilter = $state('');
  let sortBy = $state('location');
  let desc = $state(false);

  const rows = $derived([...sensors.values()].map((s) => ({ s, st: sensorState(s, live.now) })));
  const locations = $derived([...new Set(rows.map((r) => locName(r.s)))].sort(compareText));

  function keep(r) {
    if (locFilter && locName(r.s) !== locFilter) return false;
    const down = r.st === 'offline' || r.st === 'stale';
    if (filter === 'attention' && r.st === 'ok') return false;
    if (filter === 'down' && !down) return false;
    if (['alarm', 'error', 'ok'].includes(filter) && r.st !== filter) return false;
    const q = query.trim().toLowerCase();
    return !q || [displayName(r.s), r.s.mac, r.s.device_id, r.s.location, r.s.ip]
      .some((v) => v && String(v).toLowerCase().includes(q));
  }

  const byName = (a, b) => compareText(locName(a.s), locName(b.s)) || compareText(displayName(a.s), displayName(b.s));
  const num = (v) => (v == null ? -Infinity : v);
  const SORTS = {
    name: (a, b) => compareText(displayName(a.s), displayName(b.s)) || byName(a, b),
    location: byName,
    state: (a, b) => STATE_RANK[a.st] - STATE_RANK[b.st] || byName(a, b),
    temperature: (a, b) => num(a.s.temperature) - num(b.s.temperature) || byName(a, b),
    humidity: (a, b) => num(a.s.humidity) - num(b.s.humidity) || byName(a, b),
    updated: (a, b) => num(Date.parse(a.s.received_at)) - num(Date.parse(b.s.received_at)) || byName(a, b),
    mac: (a, b) => compareText(a.s.mac, b.s.mac),
    ip: (a, b) => compareText(a.s.ip, b.s.ip) || byName(a, b),
  };
  const shown = $derived.by(() => {
    const list = rows.filter(keep).sort(SORTS[sortBy]);
    return desc ? list.reverse() : list;
  });

  function sort(id) {
    if (sortBy === id) desc = !desc;
    else { sortBy = id; desc = id === 'updated' || id === 'temperature' || id === 'humidity'; }
  }
  const setFilter = (id) => replaceHash(liveHref(id));
  const vstatus = (code) => (code && code !== 'OK' ? VALUE_STATUS[code] : null);
</script>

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
      <button class="btn" aria-pressed={filter === f.id} onclick={() => setFilter(f.id)}>{f.label}</button>
    {/each}
  </div>
  <span class="result">{shown.length} of {rows.length} sensors</span>
</div>

<div class="panel wrap">
  <table class="data">
    <thead>
      <tr>
        {#each COLUMNS as c (c.id)}
          <th class:num={c.num} class="col-{c.id}" aria-sort={sortBy === c.id ? (desc ? 'descending' : 'ascending') : 'none'}>
            <button onclick={() => sort(c.id)}>{c.label}<span class="arrow" aria-hidden="true">{sortBy === c.id ? (desc ? '▼' : '▲') : ''}</span></button>
          </th>
        {/each}
      </tr>
    </thead>
    <tbody>
      {#each shown as r (r.s.mac)}
        {@const fresh = r.st !== 'offline' && r.st !== 'stale'}
        <tr class="st-{r.st}">
          <td class="col-name">
            {#if r.s.sensor_id}<a href={sensorHref(r.s.sensor_id)}>{displayName(r.s)}</a>{:else}{displayName(r.s)}{/if}
            {#if r.s.simulated}<span class="tag" title="Device is in simulation mode">sim</span>{/if}
            <span class="sub">{locName(r.s)}</span>
          </td>
          <td class="col-location">{locName(r.s)}</td>
          <td class="num" class:dim={!fresh}>
            <span class="cell"><span class="mono val">{fmtValue(r.s.temperature)}</span>
            <span class="slot">{#if fresh && vstatus(r.s.temperature_status)}<StatusBadge compact info={vstatus(r.s.temperature_status)} />{/if}</span></span>
          </td>
          <td class="num" class:dim={!fresh}>
            <span class="cell"><span class="mono val">{fmtValue(r.s.humidity)}</span>
            <span class="slot">{#if fresh && vstatus(r.s.humidity_status)}<StatusBadge compact info={vstatus(r.s.humidity_status)} />{/if}</span></span>
          </td>
          <td><StatusBadge compact info={STATE_INFO[r.st]} /></td>
          <td class="num muted">{r.s.received_at ? fmtAgo(r.s.received_at, live.now) : '–'}</td>
          <td class="col-ip"><DeviceLink ip={r.s.ip} /></td>
          <td class="mono muted small">{r.s.mac}</td>
        </tr>
      {:else}
        <tr><td colspan={COLUMNS.length} class="none">
          {rows.length ? 'No sensors match these filters.' : live.everConnected ? 'No sensors yet.' : 'Connecting to the live feed…'}
        </td></tr>
      {/each}
    </tbody>
  </table>
</div>

<style>
  .filters { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 14px; }
  .search { flex: 1 1 240px; max-width: 340px; }
  .col-ip { font-size: 12.5px; }
  .search input { width: 100%; }
  .seg { display: inline-flex; gap: 4px; flex-wrap: wrap; }
  .result { margin-left: auto; color: var(--ink-2); font-size: 13px; }

  .wrap { padding: 0; overflow-x: auto; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th { position: sticky; top: 0; z-index: 1; text-align: left; padding: 0; border-bottom: 1px solid var(--border); white-space: nowrap; }
  th button {
    all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 4px; width: 100%;
    padding: 9px 12px; cursor: pointer; font: inherit; color: inherit; letter-spacing: inherit; text-transform: inherit;
  }
  th.num button { justify-content: flex-end; }
  th button:hover { color: var(--ink); }
  th button:focus-visible { outline: 2px solid var(--focus); outline-offset: -2px; }
  .arrow { font-size: 8px; min-width: 8px; }
  td { padding: 8px 12px; border-bottom: 1px solid var(--grid); white-space: nowrap; vertical-align: middle; }
  tbody tr:hover { background: var(--surface-2); }
  tr.st-alarm td:first-child { box-shadow: inset 3px 0 0 var(--critical); }
  tr.st-error td:first-child { box-shadow: inset 3px 0 0 var(--warning); }
  .num { text-align: right; }
  /* Value, then a fixed slot for its High/Low badge, so digits line up */
  .cell { display: inline-flex; align-items: center; justify-content: flex-end; gap: 6px; }
  .slot { display: inline-flex; width: 50px; }
  .sub { display: none; }
  .val { font-weight: 700; font-size: 13.5px; }
  .dim .val { color: var(--ink-2); font-weight: 500; }
  .col-name a { font-weight: 600; color: var(--ink); text-decoration: none; }
  .col-name a:hover { color: var(--accent); text-decoration: underline; }
  .tag { margin-left: 6px; font-size: 10.5px; padding: 0 5px; border-radius: 5px; background: var(--surface-2); color: var(--ink-2); border: 1px solid var(--border); }
  .muted { color: var(--ink-2); }
  .small { font-size: 11.5px; }
  .none { text-align: center; color: var(--ink-2); padding: 28px; }

  @media (max-width: 760px) {
    .search { flex-basis: 100%; max-width: none; }
    .filters label:not(.search) { flex: 1; }
    .filters select { width: 100%; }
    .seg { flex-wrap: nowrap; overflow-x: auto; width: 100%; }
    .result { margin-left: 0; }
    /* Keep the sensor name visible while the table scrolls sideways */
    .col-name { position: sticky; left: 0; z-index: 2; background: var(--surface); max-width: 150px; overflow: hidden; text-overflow: ellipsis; }
    th.col-name { z-index: 3; background: var(--surface-2); }
    .col-mac, .col-location { display: none; }
    td.col-ip { font-size: 12px; }
    .sub { display: block; font-size: 11.5px; color: var(--ink-2); overflow: hidden; text-overflow: ellipsis; }
    td.small { display: none; }
  }
  @media print {
    .filters { display: none; }
    th { position: static; }
  }
</style>
