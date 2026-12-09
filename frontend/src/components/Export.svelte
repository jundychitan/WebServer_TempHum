<script>
  // Range extraction: pick a date/time range (PHT), sensors and row type, then
  // browse a sortable table, compare sensors in graphs, read per-sensor
  // statistics, and download the same rows as an Excel file.
  import SensorPicker from './SensorPicker.svelte';
  import ReadingsTable from './ReadingsTable.svelte';
  import SummaryTable from './SummaryTable.svelte';
  import CompareChart from './CompareChart.svelte';
  import { downloadExport, fetchCompare, fetchReadings, fetchSensors, fetchSummary } from '../lib/api.js';
  import { fmtDateTime, fmtInt, fmtPhtInput, fromPhtInput, rangePresets } from '../lib/format.js';
  import { replaceHash, route } from '../lib/router.svelte.js';

  const INTERVALS = [
    [0, 'Every reading'], [300, '5-minute averages'], [900, '15-minute averages'], [1800, '30-minute averages'],
    [3600, 'Hourly averages'], [10800, '3-hour averages'], [21600, '6-hour averages'],
    [43200, '12-hour averages'], [86400, 'Daily averages'],
  ];
  const TABS = [['table', 'Table'], ['graphs', 'Graphs'], ['summary', 'Summary']];
  const MAX_COMPARE = 8;
  const PAGE_SIZE = 100;
  const STATUS_SORTS = ['temperature_status', 'humidity_status'];

  // ---- form state (from the address bar, else the last 24 h) ----
  const init = new URLSearchParams(route.query);
  const preset24 = rangePresets()[0];
  const validInput = (s) => !!s && /^\d{4}-\d\d-\d\dT\d\d:\d\d$/.test(s);
  let form = $state({
    from: validInput(init.get('from')) ? init.get('from') : preset24.from,
    to: validInput(init.get('to')) ? init.get('to') : preset24.to,
    sensors: (init.get('sensors') || '').split(',').map(Number).filter((n) => n > 0),
    interval: INTERVALS.some(([v]) => v === Number(init.get('interval'))) ? Number(init.get('interval')) : 0,
    sim: init.get('sim') !== '0',
  });
  let formError = $state('');

  /** @type {import('../lib/api.js').RangeQuery | null} */
  let applied = $state(null);
  let tab = $state(TABS.some(([t]) => t === init.get('tab')) ? init.get('tab') : 'table');
  let sort = $state('ts');
  let order = $state(/** @type {'asc'|'desc'} */ ('asc'));
  let page = $state(1);

  let sensorList = $state([]);
  let sensorsError = $state('');

  let table = $state(null), tableLoading = $state(false), tableError = $state('');
  let summary = $state(null), summaryLoading = $state(false), summaryError = $state('');
  let compare = $state(null), compareLoading = $state(false), compareError = $state('');
  let summaryFor = null, compareFor = null;            // the applied query each result belongs to

  let exporting = $state(false), exportError = $state(''), exportDone = $state(''), exportSecs = $state(0);

  // Colour slot per sensor, kept while the sensor stays selected
  let slots = $state(/** @type {Record<number, number>} */ ({}));

  const dirty = $derived(!applied || JSON.stringify(form) !== JSON.stringify(applied));
  const nameOf = $derived(Object.fromEntries(sensorList.map((s) => [s.id, s.display_name])));
  const selectedCount = $derived(applied ? (applied.sensors.length || sensorList.length) : 0);

  $effect(() => {
    const ac = new AbortController();
    fetchSensors(ac.signal).then((list) => (sensorList = list)).catch((e) => {
      if (e.name !== 'AbortError') sensorsError = e.message;
    });
    return () => ac.abort();
  });

  function apply() {
    if (!form.from || !form.to) { formError = 'Enter both a start and an end.'; return; }
    if (fromPhtInput(form.from) >= fromPhtInput(form.to)) { formError = 'The start must be before the end.'; return; }
    formError = '';
    if (form.interval && STATUS_SORTS.includes(sort)) sort = 'ts';
    const ids = form.sensors;
    if (ids.length <= MAX_COMPARE) {
      const next = /** @type {Record<number, number>} */ ({});
      for (const id of ids) if (slots[id]) next[id] = slots[id];
      for (const id of ids) {
        if (next[id]) continue;
        const used = new Set(Object.values(next));
        next[id] = [1, 2, 3, 4, 5, 6, 7, 8].find((n) => !used.has(n));
      }
      slots = next;
    }
    applied = { ...form, sensors: [...form.sensors] };
    page = 1;
    exportError = exportDone = '';
    const p = new URLSearchParams({ from: applied.from, to: applied.to });
    if (applied.sensors.length) p.set('sensors', applied.sensors.join(','));
    if (applied.interval) p.set('interval', String(applied.interval));
    if (!applied.sim) p.set('sim', '0');
    if (tab !== 'table') p.set('tab', tab);
    replaceHash(`#/export?${p}`);
  }

  function preset(p) {
    form.from = p.from;
    form.to = p.to;
    apply();
  }

  // Show the default (or linked) range straight away
  apply();

  // ---- data loading ----
  $effect(() => {
    if (!applied) return;
    const q = applied, opts = { sort, order, page, pageSize: PAGE_SIZE };
    const ac = new AbortController();
    tableLoading = true; tableError = '';
    fetchReadings(q, opts, ac.signal)
      .then((d) => { table = d; tableLoading = false; })
      .catch((e) => { if (e.name !== 'AbortError') { tableError = e.message; tableLoading = false; } });
    return () => ac.abort();
  });

  $effect(() => {
    if (!applied || tab !== 'summary' || summaryFor === applied) return;
    const q = applied;
    const ac = new AbortController();
    summaryLoading = true; summaryError = '';
    fetchSummary(q, ac.signal)
      .then((d) => { summary = d; summaryFor = q; summaryLoading = false; })
      .catch((e) => { if (e.name !== 'AbortError') { summaryError = e.message; summaryLoading = false; } });
    return () => ac.abort();
  });

  const canCompare = $derived(!!applied && applied.sensors.length >= 1 && applied.sensors.length <= MAX_COMPARE);
  $effect(() => {
    if (!applied || tab !== 'graphs' || !canCompare || compareFor === applied) return;
    const q = applied;
    const ac = new AbortController();
    compareLoading = true; compareError = '';
    fetchCompare(q, ac.signal)
      .then((d) => { compare = d; compareFor = q; compareLoading = false; })
      .catch((e) => { if (e.name !== 'AbortError') { compareError = e.message; compareLoading = false; } });
    return () => ac.abort();
  });

  function setTab(t) {
    tab = t;
    if (!applied) return;
    const p = new URLSearchParams(route.query);
    if (t === 'table') p.delete('tab'); else p.set('tab', t);
    replaceHash(`#/export?${p}`);
  }

  function onsort(col) {
    if (sort === col) order = order === 'asc' ? 'desc' : 'asc';
    else { sort = col; order = col === 'ts' || col === 'location' || col === 'sensor' ? 'asc' : 'desc'; }
    page = 1;
  }

  // ---- graphs ----
  function sameLimits(keyLo, keyHi) {
    const chosen = sensorList.filter((s) => applied?.sensors.includes(s.id));
    if (!chosen.length) return { limits: null, note: '' };
    const lo = chosen[0][keyLo], hi = chosen[0][keyHi];
    if (chosen.every((s) => s[keyLo] === lo && s[keyHi] === hi)) return { limits: { low: lo, high: hi }, note: '' };
    return { limits: null, note: 'limits differ, not drawn' };
  }
  const tempLimits = $derived(sameLimits('temp_low', 'temp_high'));
  const humLimits = $derived(sameLimits('hum_low', 'hum_high'));
  const chartSeries = $derived.by(() => {
    if (!compare) return null;
    const mk = (key) => compare.sensors.map((s) => ({
      id: s.sensor_id, name: nameOf[s.sensor_id] ?? `Sensor ${s.sensor_id}`,
      colorVar: `--cat-${slots[s.sensor_id] ?? 1}`, values: s[key],
    }));
    return { temperature: mk('temperature'), humidity: mk('humidity') };
  });
  const span = $derived(applied ? { startS: fromPhtInput(applied.from).getTime() / 1000, endS: fromPhtInput(applied.to).getTime() / 1000 } : null);

  // ---- Excel ----
  const tooMany = $derived(!!table && table.total > table.export_max_rows);
  async function download() {
    if (!applied) return;
    exporting = true; exportError = exportDone = ''; exportSecs = 0;
    const timer = setInterval(() => exportSecs++, 1000);
    try {
      const name = await downloadExport(applied, { sort, order });
      exportDone = `Saved ${name}`;
    } catch (e) {
      exportError = e.message;
    } finally {
      clearInterval(timer);
      exporting = false;
    }
  }
</script>

<div class="page">
  <div class="print-head">
    <img src="/logo.png" alt="" width="40" height="32" />
    <div><strong>Temperature &amp; Humidity Monitoring: data report</strong>
      <span>Printed {fmtDateTime(new Date())} PHT</span></div>
  </div>

  <form class="panel query no-print" onsubmit={(e) => { e.preventDefault(); apply(); }}>
    <div class="row">
      <label class="field date">
        <span class="lbl">From (PHT)</span>
        <input class="control" type="datetime-local" bind:value={form.from} required />
      </label>
      <label class="field date">
        <span class="lbl">To (PHT)</span>
        <input class="control" type="datetime-local" bind:value={form.to} required />
      </label>
      <div class="field presets" role="group" aria-label="Quick ranges">
        <span class="lbl">Quick ranges</span>
        <div class="chips">
          {#each rangePresets() as p (p.id)}
            <button type="button" class="btn small" onclick={() => preset(p)}
                    aria-pressed={form.from === p.from && form.to === p.to}>{p.label}</button>
          {/each}
        </div>
      </div>
    </div>

    <div class="row">
      <div class="field grow">
        <span class="lbl" id="sensors-lbl">Sensors</span>
        {#if sensorsError}<span class="err">Could not load sensors: {sensorsError}</span>
        {:else}<SensorPicker sensors={sensorList} bind:selected={form.sensors} />{/if}
      </div>
      <label class="field">
        <span class="lbl">Rows</span>
        <select class="control" bind:value={form.interval}>
          {#each INTERVALS as [v, label]}<option value={v}>{label}</option>{/each}
        </select>
      </label>
      <label class="check">
        <input type="checkbox" bind:checked={form.sim} /> Include simulated data
      </label>
      <div class="actions">
        <button type="submit" class="btn" class:primary={dirty}>Show data</button>
      </div>
    </div>
    {#if formError}<p class="err" role="alert">{formError}</p>{/if}
  </form>

  {#if applied}
    <div class="resultbar">
      <div class="what">
        <strong class="num">{table ? fmtInt(table.total) : '…'}</strong>
        {applied.interval ? 'averaged rows' : 'readings'} ·
        {applied.sensors.length ? `${selectedCount} sensor${selectedCount === 1 ? '' : 's'}` : 'all sensors'} ·
        <span class="num">{fmtPhtInput(applied.from)} – {fmtPhtInput(applied.to)} PHT</span>
        {#if !applied.sim}· simulated data excluded{/if}
        {#if dirty}<span class="pending">Filters changed: press Show data</span>{/if}
      </div>
      <div class="xl no-print">
        <button class="btn" onclick={() => print()} disabled={!table || table.total === 0}
                title="Print or save as PDF what this tab shows">Print / PDF</button>
        <button class="btn primary" onclick={download} disabled={exporting || !table || table.total === 0 || tooMany}>
          {exporting ? `Preparing Excel… ${exportSecs} s` : 'Download Excel (.xlsx)'}
        </button>
      </div>
    </div>
    {#if tooMany}
      <p class="msg warn" role="status">Too many rows for one Excel file ({fmtInt(table.total)}; the limit is {fmtInt(table.export_max_rows)}). Choose a shorter range, fewer sensors or averaged rows.</p>
    {/if}
    {#if exporting && exportSecs >= 5}<p class="msg" role="status">Large exports take up to a few minutes. Keep this page open.</p>{/if}
    {#if exportError}<p class="msg error" role="alert">Export failed: {exportError}</p>{/if}
    {#if exportDone}<p class="msg ok" role="status">{exportDone}</p>{/if}

    <div class="tabs no-print" role="tablist" aria-label="Views">
      {#each TABS as [id, label] (id)}
        <button role="tab" class="tab" aria-selected={tab === id} onclick={() => setTab(id)}>{label}</button>
      {/each}
    </div>

    {#if tab === 'table'}
      {#if tableError}
        <div class="panel msg error">Could not load the readings: {tableError}</div>
      {:else}
        <ReadingsTable data={table} averaged={!!applied.interval} {sort} {order} loading={tableLoading}
                       {onsort} onpage={(p) => { page = p; }} />
      {/if}
    {:else if tab === 'graphs'}
      {#if !canCompare}
        <div class="panel empty">
          <p><strong>Pick up to {MAX_COMPARE} sensors to compare them in graphs.</strong></p>
          <p>Graphs show one line per sensor, so they need a short list. The table, summary and Excel file work with any number of sensors.</p>
        </div>
      {:else if compareError}
        <div class="panel msg error">Could not load the graphs: {compareError}</div>
      {:else if chartSeries && span}
        <div class="charts">
          <CompareChart title="Temperature" unit="°C" t={compare.t} series={chartSeries.temperature}
            limits={tempLimits.limits} limitsNote={tempLimits.note}
            startS={span.startS} endS={span.endS} bucketS={compare.bucket_s} syncKey="compare" dimmed={compareLoading} />
          <CompareChart title="Humidity" unit="%RH" t={compare.t} series={chartSeries.humidity}
            limits={humLimits.limits} limitsNote={humLimits.note}
            startS={span.startS} endS={span.endS} bucketS={compare.bucket_s} syncKey="compare" dimmed={compareLoading} />
        </div>
      {:else}
        <div class="panel empty"><p>Loading graphs…</p></div>
      {/if}
    {:else}
      {#if summaryError}
        <div class="panel msg error">Could not load the summary: {summaryError}</div>
      {:else if summary}
        <SummaryTable data={summary} loading={summaryLoading} />
      {:else}
        <div class="panel empty"><p>Loading summary…</p></div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  .print-head { display: none; }
  .xl { display: flex; flex-wrap: wrap; gap: 8px; }
  .query { display: flex; flex-direction: column; gap: 12px; margin-bottom: 14px; }
  .row { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px 14px; }
  .field { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
  .field.grow { flex: 1 1 280px; max-width: 520px; }
  .lbl { font-size: 10.5px; color: var(--ink-2); font-weight: 700; letter-spacing: .04em; text-transform: uppercase; }
  .chips { display: flex; flex-wrap: wrap; gap: 4px; }
  .btn.small { height: 30px; padding: 0 10px; font-size: 13px; }
  .check { display: inline-flex; align-items: center; gap: 8px; height: 34px; cursor: pointer; }
  .check input { width: 16px; height: 16px; margin: 0; accent-color: var(--accent); }
  .actions { margin-left: auto; }
  .err { color: var(--critical); font-size: 13px; margin: 0; }

  .resultbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 10px; }
  .what { color: var(--ink-2); font-size: 13.5px; }
  .what strong { color: var(--ink); font-size: 16px; }
  .pending { margin-left: 8px; padding: 1px 8px; border-radius: 10px; background: var(--surface-2); color: var(--ink); font-size: 12px; }

  .msg { margin: 0 0 10px; font-size: 13px; }
  .msg.warn, .msg.error { padding: 8px 12px; border-radius: 8px; background: var(--surface-2); border-left: 3px solid var(--critical); }
  .msg.warn { border-left-color: var(--warning); }
  .msg.ok { color: var(--ink-2); }

  .tabs { display: flex; gap: 2px; border-bottom: 1px solid var(--border); margin-bottom: 12px; }
  .tab {
    border: 0; background: none; padding: 8px 14px; cursor: pointer; color: var(--ink-2); font-weight: 600;
    border-bottom: 2px solid transparent; margin-bottom: -1px;
  }
  .tab[aria-selected="true"] { color: var(--accent); border-bottom-color: var(--accent); }
  .tab:hover { color: var(--ink); }

  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 520px), 1fr)); gap: 12px; }
  .empty { text-align: center; color: var(--ink-2); padding: 32px 16px; }
  .empty p { margin: 4px 0; }
  .empty strong { color: var(--ink); }

  @media (max-width: 760px) {
    .field:not(.presets):not(.grow):not(.date) { flex: 1 1 140px; }
    .field input, .field select { width: 100%; }
    .field.grow, .field.date { flex-basis: 100%; max-width: none; }
    .presets { flex-basis: 100%; }
    .actions { flex: 1 1 100%; }
    .actions .btn { width: 100%; }
    .xl, .xl .btn { width: 100%; }
  }
  @media print {
    .print-head { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }
    .print-head div { display: flex; flex-direction: column; font-size: 12px; }
    .print-head strong { font-size: 15px; }
    .pending, .msg { display: none; }
    .charts { grid-template-columns: 1fr; }
  }
</style>
