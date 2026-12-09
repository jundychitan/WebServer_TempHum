<script>
  // Per-sensor statistics for the range (one row per sensor, sorted here in
  // the browser: there are at most a few hundred rows).
  import { fmtDateTime, fmtInt, fmtValue } from '../lib/format.js';
  import { sensorHref } from '../lib/router.svelte.js';
  import { compareText } from '../lib/status.js';

  /** @type {{ data: any, loading?: boolean }} */
  let { data, loading = false } = $props();

  let sort = $state('location');
  let desc = $state(false);

  const outT = (r) => r.temperature_low_count + r.temperature_high_count;
  const outH = (r) => r.humidity_low_count + r.humidity_high_count;
  const KEYS = {
    location: (r) => `${r.location}\u0000${r.sensor_name}`, sensor: (r) => r.sensor_name, readings: (r) => r.readings,
    t_min: (r) => r.temperature_min, t_avg: (r) => r.temperature_avg, t_max: (r) => r.temperature_max, t_out: outT,
    h_min: (r) => r.humidity_min, h_avg: (r) => r.humidity_avg, h_max: (r) => r.humidity_max, h_out: outH,
    errors: (r) => r.error_count, first: (r) => r.first_ts, last: (r) => r.last_ts,
  };

  const rows = $derived.by(() => {
    const items = [...(data?.items ?? [])];
    const key = KEYS[sort];
    items.sort((a, b) => {
      const x = key(a), y = key(b);
      if (x === y) return 0;
      if (x === null || x === undefined) return 1;           // missing values last
      if (y === null || y === undefined) return -1;
      const c = typeof x === 'string' ? compareText(x, y) : x - y;
      return desc ? -c : c;
    });
    return items;
  });

  function setSort(k) {
    if (sort === k) desc = !desc;
    else { sort = k; desc = !['location', 'sensor', 'first', 'last'].includes(k); }
  }
  const ariaSort = (k) => (sort === k ? (desc ? 'descending' : 'ascending') : 'none');
</script>

{#snippet head(k, label, numeric = true)}
  <th class:numeric aria-sort={ariaSort(k)} scope="col">
    <button class="sort" onclick={() => setSort(k)}>{label}<span class="arrow" aria-hidden="true">{sort === k ? (desc ? '▼' : '▲') : '↕'}</span></button>
  </th>
{/snippet}

<div class="panel wrap" class:loading>
  <table class="num">
    <thead>
      <tr class="groups">
        <th colspan="3"></th>
        <th colspan="4" class="group">Temperature °C</th>
        <th colspan="4" class="group">Humidity %RH</th>
        <th colspan="3"></th>
      </tr>
      <tr>
        {@render head('location', 'Location', false)}
        {@render head('sensor', 'Sensor', false)}
        {@render head('readings', 'Readings')}
        {@render head('t_min', 'Min')}
        {@render head('t_avg', 'Avg')}
        {@render head('t_max', 'Max')}
        {@render head('t_out', 'Outside limits')}
        {@render head('h_min', 'Min')}
        {@render head('h_avg', 'Avg')}
        {@render head('h_max', 'Max')}
        {@render head('h_out', 'Outside limits')}
        {@render head('errors', 'Errors')}
        {@render head('first', 'First reading', false)}
        {@render head('last', 'Last reading', false)}
      </tr>
    </thead>
    <tbody>
      {#each rows as r (r.sensor_id)}
        <tr>
          <td>{r.location}</td>
          <td><a href={sensorHref(r.sensor_id)} title={r.mac}>{r.sensor_name}</a>{#if r.simulated}<span class="tag">sim</span>{/if}</td>
          <td class="numeric">{fmtInt(r.readings)}</td>
          <td class="numeric start">{fmtValue(r.temperature_min, 2)}</td>
          <td class="numeric strong">{fmtValue(r.temperature_avg, 2)}</td>
          <td class="numeric">{fmtValue(r.temperature_max, 2)}</td>
          <td class="numeric">
            {#if outT(r)}<span title="Below / above limits">{#if r.temperature_low_count}▼ {fmtInt(r.temperature_low_count)}{/if}
              {#if r.temperature_high_count}▲ {fmtInt(r.temperature_high_count)}{/if}</span>{:else}<span class="dim">–</span>{/if}
          </td>
          <td class="numeric start">{fmtValue(r.humidity_min, 2)}</td>
          <td class="numeric strong">{fmtValue(r.humidity_avg, 2)}</td>
          <td class="numeric">{fmtValue(r.humidity_max, 2)}</td>
          <td class="numeric">
            {#if outH(r)}<span title="Below / above limits">{#if r.humidity_low_count}▼ {fmtInt(r.humidity_low_count)}{/if}
              {#if r.humidity_high_count}▲ {fmtInt(r.humidity_high_count)}{/if}</span>{:else}<span class="dim">–</span>{/if}
          </td>
          <td class="numeric start">{r.error_count ? fmtInt(r.error_count) : '–'}</td>
          <td>{fmtDateTime(r.first_ts)}</td>
          <td>{fmtDateTime(r.last_ts)}</td>
        </tr>
      {/each}
    </tbody>
  </table>
  {#if data && data.items.length === 0}
    <p class="empty">No saved readings match this range and these filters.</p>
  {/if}
</div>
<p class="note">▼ readings below the low limit, ▲ above the high limit. Limits are each sensor's current settings on the device.</p>

<style>
  .wrap { overflow-x: auto; padding: 0; transition: opacity .2s; }
  .wrap.loading { opacity: .55; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 6px 10px; text-align: left; border-bottom: 1px solid var(--grid); white-space: nowrap; }
  .numeric { text-align: right; }
  th { background: var(--surface); color: var(--ink-2); font-weight: 600; font-size: 12px; }
  .groups th { border-bottom: 0; padding-bottom: 0; }
  .group { text-align: center; color: var(--ink); border-bottom: 1px solid var(--grid) !important; }
  .start { border-left: 1px solid var(--grid); }
  tbody tr:hover { background: var(--hover); }
  .sort { display: inline-flex; align-items: center; gap: 4px; border: 0; padding: 0; background: none; color: inherit; font: inherit; font-weight: 600; cursor: pointer; }
  th[aria-sort="ascending"] .sort, th[aria-sort="descending"] .sort { color: var(--ink); }
  .arrow { font-size: 10px; }
  th[aria-sort="none"] .arrow { opacity: .35; }
  td a { text-decoration: none; }
  td a:hover { text-decoration: underline; }
  .tag { margin-left: 6px; }
  .strong { font-weight: 600; }
  .dim { color: var(--ink-2); }
  .empty { margin: 0; padding: 28px 16px; text-align: center; color: var(--ink-2); }
  .note { margin: 8px 2px 0; color: var(--ink-2); font-size: 12.5px; }
</style>
