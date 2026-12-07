<script>
  // Range-extraction table. Sorting and paging run on the server, so it stays
  // fast over months of readings. Two layouts: every reading (with status), or
  // averages per interval (with min–max and counts).
  import StatusBadge from './StatusBadge.svelte';
  import { VALUE_STATUS } from '../lib/status.js';
  import { fmtDateTime, fmtInt, fmtValue } from '../lib/format.js';
  import { sensorHref } from '../lib/router.svelte.js';

  /** @type {{ data: any, averaged: boolean, sort: string, order: 'asc'|'desc', loading?: boolean,
   *           onsort: (col: string) => void, onpage: (page: number) => void }} */
  let { data, averaged, sort, order, loading = false, onsort, onpage } = $props();

  // [key, label, sortable, numeric]
  /** @type {[string, string, boolean, boolean][]} */
  const RAW = [
    ['ts', 'Time (PHT)', true, false], ['location', 'Location', true, false], ['sensor', 'Sensor', true, false],
    ['temperature', 'Temperature °C', true, true], ['temperature_status', 'Status', true, false],
    ['humidity', 'Humidity %RH', true, true], ['humidity_status', 'Status', true, false],
  ];
  /** @type {[string, string, boolean, boolean][]} */
  const AVG = [
    ['ts', 'Interval start (PHT)', true, false], ['location', 'Location', true, false], ['sensor', 'Sensor', true, false],
    ['readings', 'Readings', false, true],
    ['temperature', 'Temp avg °C', true, true], ['t_range', 'min–max', false, true],
    ['humidity', 'Humidity avg %RH', true, true], ['h_range', 'min–max', false, true],
    ['alarm_readings', 'Outside limits', false, true], ['error_readings', 'Errors', false, true],
  ];
  const cols = $derived(averaged ? AVG : RAW);

  const first = $derived(data ? (data.page - 1) * data.page_size + 1 : 0);
  const last = $derived(data ? Math.min(data.page * data.page_size, data.total) : 0);

  const ariaSort = (key) => (sort === key ? (order === 'asc' ? 'ascending' : 'descending') : 'none');
</script>

<div class="panel wrap" class:loading>
  <table class="num">
    <thead>
      <tr>
        {#each cols as [key, label, sortable, numeric] (key)}
          <th class:numeric aria-sort={sortable ? ariaSort(key) : undefined} scope="col">
            {#if sortable}
              <button class="sort" onclick={() => onsort(key)}>
                {label}<span class="arrow" aria-hidden="true">{sort === key ? (order === 'asc' ? '▲' : '▼') : '↕'}</span>
              </button>
            {:else}{label}{/if}
          </th>
        {/each}
      </tr>
    </thead>
    <tbody>
      {#each data?.items ?? [] as r, i (i)}
        <tr>
          <td>{fmtDateTime(r.ts)}</td>
          <td class="text">{r.location}</td>
          <td class="text"><a href={sensorHref(r.sensor_id)} title={r.mac}>{r.sensor_name}</a>{#if r.simulated}<span class="tag">sim</span>{/if}</td>
          {#if averaged}
            <td class="numeric">{r.readings}</td>
            <td class="numeric strong">{fmtValue(r.temperature, 2)}</td>
            <td class="numeric dim">{fmtValue(r.temperature_min, 1)}–{fmtValue(r.temperature_max, 1)}</td>
            <td class="numeric strong">{fmtValue(r.humidity, 2)}</td>
            <td class="numeric dim">{fmtValue(r.humidity_min, 1)}–{fmtValue(r.humidity_max, 1)}</td>
            <td class="numeric">{r.alarm_readings || '–'}</td>
            <td class="numeric">{r.error_readings || '–'}</td>
          {:else}
            <td class="numeric strong">{fmtValue(r.temperature, 2)}</td>
            <td>{#if r.temperature_status === 'OK'}<span class="dim">OK</span>{:else}<StatusBadge compact info={VALUE_STATUS[r.temperature_status] ?? { label: r.temperature_status, icon: '?', tone: 'muted' }} />{/if}</td>
            <td class="numeric strong">{fmtValue(r.humidity, 2)}</td>
            <td>{#if r.humidity_status === 'OK'}<span class="dim">OK</span>{:else}<StatusBadge compact info={VALUE_STATUS[r.humidity_status] ?? { label: r.humidity_status, icon: '?', tone: 'muted' }} />{/if}</td>
          {/if}
        </tr>
      {/each}
    </tbody>
  </table>
  {#if data && data.total === 0}
    <p class="empty">No saved readings match this range and these filters.</p>
  {/if}
</div>

{#if data && data.total > 0}
  <nav class="pager" aria-label="Table pages">
    <span class="range num">Rows {fmtInt(first)}–{fmtInt(last)} of {fmtInt(data.total)}</span>
    <button class="btn" disabled={data.page <= 1} onclick={() => onpage(1)} aria-label="First page">«</button>
    <button class="btn" disabled={data.page <= 1} onclick={() => onpage(data.page - 1)}>‹ Prev</button>
    <span class="num">Page {fmtInt(data.page)} of {fmtInt(data.pages)}</span>
    <button class="btn" disabled={data.page >= data.pages} onclick={() => onpage(data.page + 1)}>Next ›</button>
    <button class="btn" disabled={data.page >= data.pages} onclick={() => onpage(data.pages)} aria-label="Last page">»</button>
  </nav>
{/if}

<style>
  .wrap { overflow-x: auto; padding: 0; transition: opacity .2s; }
  .wrap.loading { opacity: .55; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 6px 12px; text-align: left; border-bottom: 1px solid var(--grid); white-space: nowrap; }
  .numeric { text-align: right; }
  th { position: sticky; top: 0; background: var(--surface); color: var(--ink-2); font-weight: 600; font-size: 12px; }
  tbody tr:hover { background: var(--hover); }
  .sort {
    display: inline-flex; align-items: center; gap: 4px;
    border: 0; padding: 0; background: none; color: inherit; font: inherit; font-weight: 600; cursor: pointer;
  }
  th.numeric .sort { flex-direction: row; }
  th[aria-sort="ascending"] .sort, th[aria-sort="descending"] .sort { color: var(--ink); }
  .arrow { font-size: 10px; opacity: .8; }
  th[aria-sort="none"] .arrow { opacity: .35; }
  .text a { text-decoration: none; }
  .text a:hover { text-decoration: underline; }
  .tag { margin-left: 6px; }
  .strong { font-weight: 600; }
  .dim { color: var(--ink-2); }
  .empty { margin: 0; padding: 28px 16px; text-align: center; color: var(--ink-2); }

  .pager { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 6px; margin-top: 10px; font-size: 13px; }
  .pager .range { margin-right: auto; color: var(--ink-2); }
</style>
