<script>
  // Landing page: KPI row, one card per location (averages of current
  // readings and status counts) and a list of sensors that need attention.
  import StatusBadge from './StatusBadge.svelte';
  import { sensors, live } from '../lib/live.svelte.js';
  import { STATE_INFO, compareText, displayName, sensorState } from '../lib/status.js';
  import { STATE_RANK, locName, summarizeLocations } from '../lib/locations.js';
  import { fmtAgo, fmtValue } from '../lib/format.js';
  import { liveHref, locationHref, sensorHref } from '../lib/router.svelte.js';

  import { MediaQuery } from 'svelte/reactivity';

  // Phones list fewer events, so the location cards stay close to the top
  const narrow = new MediaQuery('max-width: 700px');
  const EVENTS_SHOWN = $derived(narrow.current ? 5 : 12);

  const all = $derived([...sensors.values()]);
  const locs = $derived(summarizeLocations(all, live.now));

  const kpi = $derived.by(() => {
    const c = { ok: 0, alarm: 0, error: 0, offline: 0, stale: 0 };
    for (const l of locs) for (const k in c) c[k] += l.counts[k];
    return { ...c, total: all.length, online: c.ok + c.alarm + c.error, down: c.offline + c.stale };
  });

  const events = $derived(all
    .map((s) => ({ s, st: sensorState(s, live.now) }))
    .filter((e) => e.st !== 'ok')
    .sort((a, b) => STATE_RANK[a.st] - STATE_RANK[b.st]
      || compareText(locName(a.s), locName(b.s)) || compareText(displayName(a.s), displayName(b.s))));

  function detail(e) {
    const s = e.s;
    if (e.st === 'alarm') {
      const parts = [];
      if (s.temperature_status === 'HIGH' || s.temperature_status === 'LOW')
        parts.push(`Temp ${s.temperature_status.toLowerCase()} ${fmtValue(s.temperature)} °C`);
      if (s.humidity_status === 'HIGH' || s.humidity_status === 'LOW')
        parts.push(`Humidity ${s.humidity_status.toLowerCase()} ${fmtValue(s.humidity)} %RH`);
      return parts.join(' · ');
    }
    if (e.st === 'error') return s.temperature_status === 'SENSOR_ERROR' && s.humidity_status === 'SENSOR_ERROR'
      ? 'Probe read failure' : s.temperature_status === 'SENSOR_ERROR' ? 'Temperature probe error' : 'Humidity probe error';
    return s.received_at ? `Last reading ${fmtAgo(s.received_at, live.now)}` : 'No readings yet';
  }
</script>

{#if all.length === 0}
  <div class="empty panel">
    {#if live.everConnected}
      <h2>No sensors yet</h2>
      <p>Point a transmitter's MQTT settings at this server. It appears here within seconds of its first reading.</p>
    {:else}
      <p>Connecting to the live feed…</p>
    {/if}
  </div>
{:else}
  <section class="kpis" aria-label="Summary">
    <div class="kpi"><span class="eyebrow">Locations</span><b class="mono">{locs.length}</b><span class="foot">with sensors</span></div>
    <div class="kpi"><span class="eyebrow">Sensors</span><b class="mono">{kpi.total}</b><span class="foot">registered</span></div>
    <a class="kpi" href={liveHref()}><span class="eyebrow">Online</span><b class="mono">{kpi.online}</b><span class="foot">reporting now</span></a>
    <a class="kpi" href={liveHref('down')} title="Offline, or no reading for 3 read intervals">
      <span class="eyebrow"><i class="dot muted"></i>Offline</span><b class="mono">{kpi.down}</b><span class="foot">offline or no data</span></a>
    <a class="kpi" href={liveHref('ok')}><span class="eyebrow"><i class="dot good"></i>Normal</span><b class="mono">{kpi.ok}</b><span class="foot">within limits</span></a>
    <a class="kpi" class:hot={kpi.alarm > 0} href={liveHref('attention')}>
      <span class="eyebrow"><i class="dot critical"></i>Alarms</span><b class="mono">{kpi.alarm}</b>
      <span class="foot">{kpi.error} sensor error{kpi.error === 1 ? '' : 's'}</span></a>
  </section>

  <div class="layout">
    <section aria-labelledby="loc-h">
      <div class="sec-head">
        <h2 id="loc-h">Locations</h2>
        <a class="btn" href={locationHref('')}>All sensor cards ›</a>
      </div>
      <div class="loc-grid">
        {#each locs as l (l.name)}
          <article class="loc panel">
            <a class="thumb" href={locationHref(l.name)}>
              <span class="code mono">{l.sensors.length} SENSOR{l.sensors.length === 1 ? '' : 'S'}</span>
              <strong>{l.name}</strong>
            </a>
            <div class="avg">
              <div><span class="eyebrow"><i class="key temp"></i>Avg temp</span>
                <b><span class="mono">{fmtValue(l.avgT)}</span><small> °C</small></b></div>
              <div><span class="eyebrow"><i class="key hum"></i>Avg humidity</span>
                <b><span class="mono">{fmtValue(l.avgH)}</span><small> %RH</small></b></div>
            </div>
            <div class="line">
              <span class="muted">Online <b class="mono">{l.online}/{l.sensors.length}</b></span>
              <span class="badges">
                {#if l.counts.alarm}<StatusBadge compact info={{ ...STATE_INFO.alarm, label: `${l.counts.alarm} alarm${l.counts.alarm === 1 ? '' : 's'}` }} />{/if}
                {#if l.counts.error}<StatusBadge compact info={{ ...STATE_INFO.error, label: `${l.counts.error} error${l.counts.error === 1 ? '' : 's'}` }} />{/if}
                {#if l.counts.offline + l.counts.stale}<StatusBadge compact info={{ ...STATE_INFO.offline, label: `${l.counts.offline + l.counts.stale} offline` }} />{/if}
                {#if l.counts.ok === l.sensors.length}<StatusBadge compact info={{ ...STATE_INFO.ok, label: 'All normal' }} />{/if}
              </span>
            </div>
            <a class="btn view" href={locationHref(l.name)}>View location ›</a>
          </article>
        {/each}
      </div>
    </section>

    <section class="panel events" aria-labelledby="ev-h">
      <div class="sec-head">
        <h2 id="ev-h">Needs attention</h2>
        <span class="count mono">{events.length}</span>
      </div>
      {#if events.length === 0}
        <p class="calm"><StatusBadge info={{ ...STATE_INFO.ok, label: 'All sensors normal' }} /></p>
      {:else}
        <ul>
          {#each events.slice(0, EVENTS_SHOWN) as e (e.s.mac)}
            <li>
              <a href={e.s.sensor_id ? sensorHref(e.s.sensor_id) : undefined}>
                <StatusBadge compact info={STATE_INFO[e.st]} />
                <span class="ev-text">
                  <strong>{displayName(e.s)}</strong>
                  <span class="muted">{locName(e.s)} · {detail(e)}</span>
                </span>
              </a>
            </li>
          {/each}
        </ul>
        {#if events.length > EVENTS_SHOWN}
          <a class="more" href={liveHref('attention')}>Show all {events.length} in the live table ›</a>
        {/if}
      {/if}
    </section>
  </div>
{/if}

<style>
  .kpis { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 12px; margin-bottom: 20px; }
  .kpi {
    display: flex; flex-direction: column; gap: 4px; padding: 14px 16px;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); box-shadow: var(--shadow);
    text-decoration: none; color: inherit;
  }
  a.kpi:hover { border-color: var(--axis); }
  .kpi.hot { border-color: var(--crit-line); box-shadow: inset 3px 0 0 var(--critical); }
  .kpi b { font-size: 24px; font-weight: 700; line-height: 1.1; }
  .kpi .foot { font-size: 11.5px; color: var(--ink-2); }
  .eyebrow { display: inline-flex; align-items: center; gap: 6px; }
  .dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; }
  .dot.good { background: var(--good); }
  .dot.critical { background: var(--critical); }
  .dot.muted { background: var(--muted); }

  .layout { display: grid; grid-template-columns: minmax(0, 1fr) 340px; gap: 20px; align-items: start; }
  .sec-head { display: flex; align-items: center; justify-content: space-between; gap: 10px; margin-bottom: 12px; }
  h2 { margin: 0; font-size: 16px; font-weight: 700; }
  .btn { text-decoration: none; display: inline-flex; align-items: center; }

  .loc-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 14px; }
  .loc { padding: 0; overflow: hidden; display: flex; flex-direction: column; }
  .thumb {
    display: flex; flex-direction: column; justify-content: flex-end; gap: 4px;
    height: 92px; padding: 14px 16px; box-sizing: border-box;
    background: var(--thumb); color: #fff; text-decoration: none;
  }
  .thumb strong { font-size: 17px; font-weight: 700; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .code { font-size: 10.5px; letter-spacing: .06em; color: #cbd5e1; }
  .thumb:hover strong { text-decoration: underline; text-underline-offset: 3px; }

  .avg { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin: 12px 14px 0; }
  .avg > div {
    display: flex; flex-direction: column; gap: 3px; padding: 9px 10px;
    background: var(--surface-2); border: 1px solid var(--border); border-radius: 7px;
  }
  .avg .eyebrow { font-size: 9.5px; }
  .avg b { font-size: 18px; font-weight: 700; }
  .avg small { font-size: 12px; font-weight: 500; color: var(--ink-2); }
  .key { display: inline-block; width: 10px; height: 2px; border-radius: 1px; }
  .key.temp { background: var(--series-temp); }
  .key.hum { background: var(--series-hum); }

  .line { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; margin: 10px 14px 0; font-size: 12.5px; }
  .muted { color: var(--ink-2); }
  .line b { color: var(--ink); }
  .badges { display: flex; flex-wrap: wrap; gap: 4px; }
  .view { margin: 12px 14px 14px; justify-content: center; }

  .events { position: sticky; top: 90px; padding: 14px 0 6px; }
  .events .sec-head { padding: 0 16px; margin-bottom: 6px; }
  .count { font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 10px; background: var(--surface-2); border: 1px solid var(--border); }
  ul { list-style: none; margin: 0; padding: 0; }
  li a {
    display: flex; align-items: flex-start; gap: 10px; padding: 9px 16px;
    border-top: 1px solid var(--grid); text-decoration: none; color: inherit;
  }
  li a[href]:hover { background: var(--hover); }
  .ev-text { display: flex; flex-direction: column; min-width: 0; font-size: 13px; }
  .ev-text strong { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ev-text .muted { font-size: 12px; }
  .more { display: block; padding: 10px 16px; border-top: 1px solid var(--grid); font-size: 13px; color: var(--accent); }
  .calm { padding: 6px 16px 10px; margin: 0; }

  .empty { text-align: center; padding: 40px 20px; color: var(--ink-2); }
  .empty h2 { color: var(--ink); margin-bottom: 6px; }
  .empty p { margin: 0; }

  @media (max-width: 1200px) {
    .kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .layout { grid-template-columns: 1fr; }
    .events { position: static; order: -1; }
  }
  @media (max-width: 700px) {
    .kpis { grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; margin-bottom: 14px; }
    .kpi { padding: 8px 8px; gap: 1px; }
    .kpi b { font-size: 19px; }
    .kpi .foot { display: none; }
    .eyebrow { font-size: 9.5px; gap: 4px; }
    .loc-grid { grid-template-columns: 1fr; gap: 10px; }
  }
  @media print {
    .layout { grid-template-columns: 1fr; }
    .events { position: static; }
    .view, .sec-head .btn { display: none; }
  }
</style>
