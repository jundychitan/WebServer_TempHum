<script>
  // Focused view of one sensor: live values, separate temperature and humidity
  // graphs (default last 24 h), a sensor switcher and a data table.
  import TimeSeriesChart from './TimeSeriesChart.svelte';
  import StatusBadge from './StatusBadge.svelte';
  import DeviceLink from './DeviceLink.svelte';
  import { fetchHistory, fetchSensor } from '../lib/api.js';
  import { sensors, live, onReading } from '../lib/live.svelte.js';
  import { STATE_INFO, VALUE_STATUS, compareText, displayName, sensorState } from '../lib/status.js';
  import { fmtAgo, fmtDateTime, fmtLimits, fmtValue, toPhtInput } from '../lib/format.js';
  import { exportHref, locationHref, sensorHref } from '../lib/router.svelte.js';

  /** @type {{ id: number }} */
  let { id } = $props();

  const RANGES = [
    { id: '24h', label: '24 hours', hours: 24 },
    { id: '7d', label: '7 days', hours: 24 * 7 },
    { id: '30d', label: '30 days', hours: 24 * 30 },
  ];
  const REFRESH_MS = 5 * 60 * 1000;
  const TABLE_PAGE = 200;

  let range = $state('24h');
  let meta = $state(null);          // /api/sensors/{id}
  let metaError = $state('');
  let hist = $state(null);          // /api/sensors/{id}/history
  let loading = $state(false);
  let histError = $state('');
  let showTable = $state(false);
  let tableRows = $state(TABLE_PAGE);

  // Live data for this sensor (from the WebSocket), if it is known there
  const liveSensor = $derived([...sensors.values()].find((s) => s.sensor_id === id) ?? null);
  const s = $derived(liveSensor ?? (meta ? { ...meta, sensor_id: meta.id, connection: meta.connection_status, received_at: meta.last_seen, interval_s: meta.read_interval_s } : null));
  const st = $derived(s ? sensorState(s, live.now) : null);
  const fresh = $derived(st !== 'offline' && st !== 'stale');

  // Switcher: every known sensor, by location then name
  const ordered = $derived([...sensors.values()]
    .filter((x) => x.sensor_id != null)
    .sort((a, b) => compareText(a.location, b.location) || compareText(displayName(a), displayName(b))));
  const pos = $derived(ordered.findIndex((x) => x.sensor_id === id));
  const prev = $derived(pos > 0 ? ordered[pos - 1] : null);
  const next = $derived(pos >= 0 && pos < ordered.length - 1 ? ordered[pos + 1] : null);
  const byLocation = $derived.by(() => {
    const m = new Map();
    for (const x of ordered) {
      const loc = x.location || 'Unassigned';
      if (!m.has(loc)) m.set(loc, []);
      m.get(loc).push(x);
    }
    return [...m.entries()];
  });

  const limits = $derived(meta
    ? { temperature: { low: meta.temp_low, high: meta.temp_high }, humidity: { low: meta.hum_low, high: meta.hum_high } }
    : s?.limits ?? null);

  // Sensor metadata (also for sensors that are not in the live feed)
  $effect(() => {
    const ctl = new AbortController();
    meta = null; metaError = '';
    fetchSensor(id, ctl.signal).then((m) => (meta = m)).catch((e) => {
      if (e.name !== 'AbortError') metaError = e.message;
    });
    return () => ctl.abort();
  });

  let ctl = null;
  async function loadHistory() {
    ctl?.abort();
    ctl = new AbortController();
    const hours = RANGES.find((r) => r.id === range).hours;
    const to = new Date();
    const from = new Date(to.getTime() - hours * 3600 * 1000);
    loading = true; histError = '';
    try {
      hist = await fetchHistory(id, from, to, ctl.signal);
    } catch (e) {
      if (e.name !== 'AbortError') histError = e.message;
    } finally {
      loading = false;
    }
  }

  // (Re)load when the sensor or range changes, and every 5 minutes
  $effect(() => {
    void id; void range;
    hist = null; tableRows = TABLE_PAGE;
    loadHistory();
    const timer = setInterval(loadHistory, REFRESH_MS);
    return () => { clearInterval(timer); ctl?.abort(); };
  });

  // A newly saved reading for this sensor: refresh the graph shortly after
  $effect(() => {
    let t = 0;
    const off = onReading((r) => {
      if (r.sensor_id === id && r.record) { clearTimeout(t); t = setTimeout(loadHistory, 3000); }
    });
    return () => { off(); clearTimeout(t); };
  });

  const span = $derived(hist ? { startS: Date.parse(hist.from) / 1000, endS: Date.parse(hist.to) / 1000 } : null);
  const bucketed = $derived(hist?.bucket_s != null);
  const tableData = $derived.by(() => {
    if (!hist) return [];
    const rows = [];
    for (let i = hist.t.length - 1; i >= 0; i--) {
      rows.push(bucketed
        ? { t: hist.t[i], temp: hist.temperature[i], tMin: hist.t_min[i], tMax: hist.t_max[i],
            hum: hist.humidity[i], hMin: hist.h_min[i], hMax: hist.h_max[i], n: hist.n[i] }
        : { t: hist.t[i], temp: hist.temperature[i], ts: hist.temperature_status[i],
            hum: hist.humidity[i], hs: hist.humidity_status[i] });
    }
    return rows;
  });

  function go(e) { location.hash = sensorHref(e.currentTarget.value); }
</script>

<nav class="crumbs" aria-label="Breadcrumb">
  <a href="#/locations">Locations</a> ›
  {#if s}<a href={locationHref(s.location || 'Unassigned')}>{s.location || 'Unassigned'}</a> ›{/if}
  <span>{s ? displayName(s) : `Sensor ${id}`}</span>
</nav>

<div class="switcher">
  <a class="btn nav" href={prev ? sensorHref(prev.sensor_id) : undefined} aria-disabled={!prev}
     title={prev ? `Previous: ${displayName(prev)}` : ''} aria-label="Previous sensor">‹<span class="wide">&nbsp;Previous</span></a>
  <label class="pick">
    <span class="visually-hidden">Choose a sensor</span>
    <select class="control" value={String(id)} onchange={go}>
      {#if pos < 0}<option value={String(id)}>{s ? displayName(s) : `Sensor ${id}`}</option>{/if}
      {#each byLocation as [loc, list]}
        <optgroup label={loc}>
          {#each list as x}<option value={String(x.sensor_id)}>{displayName(x)}</option>{/each}
        </optgroup>
      {/each}
    </select>
  </label>
  <a class="btn nav" href={next ? sensorHref(next.sensor_id) : undefined} aria-disabled={!next}
     title={next ? `Next: ${displayName(next)}` : ''} aria-label="Next sensor"><span class="wide">Next&nbsp;</span>›</a>
  {#if pos >= 0}<span class="count">{pos + 1} of {ordered.length}</span>{/if}
</div>

{#if metaError && !s}
  <div class="panel error">Sensor not found ({metaError}). <a href="#/locations">Back to all sensors</a></div>
{:else if s}
  <header class="panel head">
    <div class="ident">
      <h2 class="name">{displayName(s)} {#if s.simulated}<span class="tag" title="Device is in simulation mode">sim</span>{/if}</h2>
      <div class="sub">
        <span>{s.location || 'Unassigned'}</span>
        <span class="mono">{s.mac}</span>
        {#if !s.name}<span class="unnamed" title="Set a sensor name on the device's Program Settings page">No sensor name set on the device</span>{/if}
        <span>IP <DeviceLink ip={s.ip} /></span>
        {#if s.interval_s}<span>Reads every {s.interval_s} s</span>{/if}
        {#if s.record_interval_min}<span>Saves every {s.record_interval_min} min</span>{/if}
      </div>
      <div class="sub">
        <StatusBadge info={STATE_INFO[st]} />
        <DeviceLink ip={s.ip} button label="Device settings" />
        <span>{s.received_at ? `Last reading ${fmtAgo(s.received_at, live.now)} (${fmtDateTime(s.received_at)} PHT)` : 'No readings yet'}</span>
      </div>
    </div>
    <div class="tiles">
      <div class="tile" class:dim={!fresh}>
        <span class="t-label"><i class="key" style="background: var(--series-temp)"></i>Temperature</span>
        <span class="t-value mono">{fmtValue(s.temperature, 2)} <small>°C</small></span>
        <span class="t-foot">
          {#if fresh && VALUE_STATUS[s.temperature_status]}<StatusBadge info={VALUE_STATUS[s.temperature_status]} compact />{/if}
          {fmtLimits(limits?.temperature, '°C')}
        </span>
      </div>
      <div class="tile" class:dim={!fresh}>
        <span class="t-label"><i class="key" style="background: var(--series-hum)"></i>Humidity</span>
        <span class="t-value mono">{fmtValue(s.humidity, 2)} <small>%RH</small></span>
        <span class="t-foot">
          {#if fresh && VALUE_STATUS[s.humidity_status]}<StatusBadge info={VALUE_STATUS[s.humidity_status]} compact />{/if}
          {fmtLimits(limits?.humidity, '%RH')}
        </span>
      </div>
    </div>
  </header>

  <div class="rangebar">
    <div class="seg" role="group" aria-label="Time range">
      {#each RANGES as r}
        <button class="btn" aria-pressed={range === r.id} onclick={() => (range = r.id)}>{r.label}</button>
      {/each}
    </div>
    <span class="note">
      {#if span}{fmtDateTime(span.startS)} – {fmtDateTime(span.endS)} PHT{/if}
      {#if loading}· updating…{/if}
    </span>
    {#if span}
      <a class="btn link-btn" href={exportHref({ from: toPhtInput(new Date(span.startS * 1000)), to: toPhtInput(new Date(span.endS * 1000 + 60_000)), sensors: [id] })}>Export this range…</a>
    {/if}
  </div>

  {#if histError}
    <div class="panel error">Could not load the history: {histError} <button class="btn" onclick={loadHistory}>Retry</button></div>
  {:else if hist && span}
    <div class="charts">
      <TimeSeriesChart title="Temperature" unit="°C" colorVar="--series-temp" t={hist.t} v={hist.temperature}
        vMin={bucketed ? hist.t_min : null} vMax={bucketed ? hist.t_max : null} limits={limits?.temperature}
        startS={span.startS} endS={span.endS} bucketS={hist.bucket_s} syncKey="detail" dimmed={loading} />
      <TimeSeriesChart title="Humidity" unit="%RH" colorVar="--series-hum" t={hist.t} v={hist.humidity}
        vMin={bucketed ? hist.h_min : null} vMax={bucketed ? hist.h_max : null} limits={limits?.humidity}
        startS={span.startS} endS={span.endS} bucketS={hist.bucket_s} syncKey="detail" dimmed={loading} />
    </div>
    {#if hist.t.length === 0}
      <p class="note center">No saved readings in this period. Only readings marked for recording are stored; live readings are not.</p>
    {/if}

    <div class="tablebar">
      <button class="btn" aria-expanded={showTable} onclick={() => (showTable = !showTable)}>
        {showTable ? 'Hide' : 'Show'} data table ({hist.t.length} {bucketed ? 'averaged rows' : 'readings'})
      </button>
    </div>
    {#if showTable}
      <div class="panel tablewrap">
        <table class="num data">
          <thead>
            {#if bucketed}
              <tr><th>Period start (PHT)</th><th>Temp avg °C</th><th>min</th><th>max</th><th>Humidity avg %RH</th><th>min</th><th>max</th><th>Readings</th></tr>
            {:else}
              <tr><th>Time (PHT)</th><th>Temperature °C</th><th>Status</th><th>Humidity %RH</th><th>Status</th></tr>
            {/if}
          </thead>
          <tbody>
            {#each tableData.slice(0, tableRows) as r (r.t)}
              {#if bucketed}
                <tr><td>{fmtDateTime(r.t)}</td><td>{fmtValue(r.temp, 2)}</td><td>{fmtValue(r.tMin, 2)}</td><td>{fmtValue(r.tMax, 2)}</td>
                    <td>{fmtValue(r.hum, 2)}</td><td>{fmtValue(r.hMin, 2)}</td><td>{fmtValue(r.hMax, 2)}</td><td>{r.n}</td></tr>
              {:else}
                <tr><td>{fmtDateTime(r.t)}</td><td>{fmtValue(r.temp, 2)}</td><td>{VALUE_STATUS[r.ts]?.label ?? r.ts}</td>
                    <td>{fmtValue(r.hum, 2)}</td><td>{VALUE_STATUS[r.hs]?.label ?? r.hs}</td></tr>
              {/if}
            {/each}
          </tbody>
        </table>
        {#if tableData.length > tableRows}
          <button class="btn more" onclick={() => (tableRows += TABLE_PAGE)}>Show {Math.min(TABLE_PAGE, tableData.length - tableRows)} more</button>
        {/if}
      </div>
    {/if}
  {:else}
    <div class="charts placeholder"><div class="panel ghost"></div><div class="panel ghost"></div></div>
  {/if}
{:else}
  <p class="note">Loading sensor…</p>
{/if}

<style>
  .crumbs { margin-bottom: 10px; font-size: 13px; color: var(--ink-2); }
  .crumbs a { color: var(--ink-2); text-decoration: none; }
  .crumbs a:hover { color: var(--ink); text-decoration: underline; }

  .switcher { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 14px; }
  .pick { flex: 0 1 320px; }
  .pick select { width: 100%; }
  .nav { display: inline-flex; align-items: center; text-decoration: none; }
  .nav[aria-disabled="true"] { opacity: .4; pointer-events: none; }
  .count { color: var(--ink-2); font-size: 13px; }

  .panel.error { margin-bottom: 14px; }

  .head { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 16px; margin-bottom: 14px; }
  .ident { display: flex; flex-direction: column; gap: 6px; min-width: 0; }
  .name { margin: 0; font-size: 20px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .tag { font-size: 10.5px; font-weight: 500; padding: 0 5px; border-radius: 5px; background: var(--surface-2); color: var(--ink-2); border: 1px solid var(--border); }
  .sub { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 14px; color: var(--ink-2); font-size: 13px; }
  .unnamed { font-style: italic; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 12px; }

  .tiles { display: flex; gap: 12px; flex-wrap: wrap; }
  .tile { display: flex; flex-direction: column; gap: 4px; min-width: 190px; padding: 10px 14px; border-radius: 8px; background: var(--surface-2); border: 1px solid var(--border); }
  .tile.dim .t-value { color: var(--ink-2); }
  .t-label { display: flex; align-items: center; gap: 6px; font-size: 10.5px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; color: var(--ink-2); }
  .key { display: inline-block; width: 14px; height: 2px; border-radius: 1px; }
  .t-value { font-size: 28px; font-weight: 700; line-height: 1.15; letter-spacing: -.02em; }
  .t-value small { font-size: 15px; font-weight: 500; color: var(--ink-2); }
  .t-foot { display: flex; align-items: center; flex-wrap: wrap; gap: 4px 8px; font-size: 12px; color: var(--ink-2); }

  .rangebar { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-bottom: 12px; }
  .seg { display: inline-flex; gap: 4px; }
  .note { color: var(--ink-2); font-size: 13px; }
  .link-btn { display: inline-flex; align-items: center; margin-left: auto; text-decoration: none; }
  .note.center { text-align: center; }

  .charts { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 480px), 1fr)); gap: 12px; }
  .ghost { height: 310px; opacity: .5; }

  .tablebar { margin: 14px 0 10px; }
  .tablewrap { overflow-x: auto; padding: 0; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 6px 12px; text-align: right; border-bottom: 1px solid var(--grid); white-space: nowrap; }
  th:first-child, td:first-child { text-align: left; }
  th { position: sticky; top: 0; }
  .more { margin: 10px 12px; }

  @media (max-width: 760px) {
    .switcher { flex-wrap: nowrap; }
    .pick { flex: 1 1 auto; min-width: 0; }
    .wide, .count { display: none; }
    .tiles { width: 100%; }
    .tile { flex: 1 1 0; min-width: 0; }
    .t-value { font-size: 24px; }
  }
</style>
