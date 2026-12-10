<script>
  import Sparkline from './Sparkline.svelte';
  import StatusBadge from './StatusBadge.svelte';
  import DeviceLink from './DeviceLink.svelte';
  import { STATE_INFO, VALUE_STATUS, displayName, sensorState } from '../lib/status.js';
  import { fmtAgo, fmtValue } from '../lib/format.js';
  import { live } from '../lib/live.svelte.js';
  import { sensorHref } from '../lib/router.svelte.js';

  /** @type {{ sensor: any, spark: any, sparkState: 'idle'|'loading'|'ready'|'error', endS: number, bucketS: number }} */
  let { sensor, spark, sparkState, endS, bucketS } = $props();

  const state = $derived(sensorState(sensor, live.now));
  const fresh = $derived(state !== 'offline' && state !== 'stale');
  const tStatus = $derived(VALUE_STATUS[sensor.temperature_status]);
  const hStatus = $derived(VALUE_STATUS[sensor.humidity_status]);
</script>

<article class="card state-{state}" class:linked={!!sensor.sensor_id}>
  <div class="top">
    <div class="name">
      {#if sensor.sensor_id}
        <!-- The name's link covers the whole card; the IP link sits above it -->
        <a class="stretch" href={sensorHref(sensor.sensor_id)} aria-label="{displayName(sensor)}, {STATE_INFO[state].label}"
           title={sensor.name ? `${sensor.name} (${sensor.device_id ?? sensor.mac})` : undefined}><strong>{displayName(sensor)}</strong></a>
      {:else}
        <strong>{displayName(sensor)}</strong>
      {/if}
      {#if sensor.simulated}<span class="tag" title="Device is in simulation mode">sim</span>{/if}
    </div>
    <StatusBadge info={STATE_INFO[state]} compact />
  </div>

  <div class="values" class:dim={!fresh}>
    <div class="value">
      <span class="label eyebrow"><i class="key" style="background: var(--series-temp)"></i>Temperature</span>
      <span class="reading"><span class="big mono">{fmtValue(sensor.temperature)}</span> °C</span>
      <span class="vbadge">{#if fresh && tStatus && sensor.temperature_status !== 'OK'}<StatusBadge info={tStatus} compact />{/if}</span>
    </div>
    <div class="value">
      <span class="label eyebrow"><i class="key" style="background: var(--series-hum)"></i>Humidity</span>
      <span class="reading"><span class="big mono">{fmtValue(sensor.humidity)}</span> %RH</span>
      <span class="vbadge">{#if fresh && hStatus && sensor.humidity_status !== 'OK'}<StatusBadge info={hStatus} compact />{/if}</span>
    </div>
  </div>

  <div class="sparkhead eyebrow">Last 24 h</div>
  <div class="sparks" class:refreshing={sparkState === 'loading' && spark}>
    {#if spark}
      <Sparkline t={spark.t} values={spark.temperature} color="var(--series-temp)" unit="°C" label="Temperature" {bucketS} {endS} />
      <Sparkline t={spark.t} values={spark.humidity} color="var(--series-hum)" unit="%RH" label="Humidity" {bucketS} {endS} />
    {:else if sparkState === 'ready'}
      <p class="note">Live only: no saved readings</p>
    {:else if sparkState === 'error'}
      <p class="note">24 h history unavailable</p>
    {:else}
      <p class="note placeholder" aria-hidden="true">&nbsp;</p>
    {/if}
  </div>

  <div class="foot">
    <span>{sensor.received_at ? `Updated ${fmtAgo(sensor.received_at, live.now)}` : 'No data yet'}</span>
    <span class="ipcell" title={sensor.mac}><DeviceLink ip={sensor.ip} /></span>
  </div>
</article>

<style>
  .card {
    display: flex; flex-direction: column; gap: 10px;
    padding: 12px 14px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    box-shadow: var(--shadow);
    text-decoration: none;
    min-width: 0;
    transition: box-shadow .15s, border-color .15s;
  }
  .card { position: relative; }
  .card.linked:hover { border-color: var(--accent); }
  .card:focus-within { outline: 2px solid var(--focus); outline-offset: 1px; }
  .stretch { color: inherit; text-decoration: none; min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .stretch::after { content: ''; position: absolute; inset: 0; border-radius: var(--radius); }
  .stretch:focus-visible { outline: none; }
  .ipcell { font-size: 11.5px; }
  .card.state-alarm { box-shadow: inset 3px 0 0 var(--critical); border-color: var(--crit-line); }
  .card.state-error { box-shadow: inset 3px 0 0 var(--warning); border-color: var(--warn-line); }

  .top { display: flex; justify-content: space-between; align-items: center; gap: 8px; }
  .name { display: flex; align-items: center; gap: 6px; min-width: 0; }
  .name strong { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-weight: 600; }
  .tag { font-size: 10.5px; padding: 0 5px; border-radius: 5px; background: var(--surface-2); color: var(--ink-2); border: 1px solid var(--border); }

  .values { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }
  .value { padding: 8px 10px; background: var(--surface-2); border: 1px solid var(--border); border-radius: 7px; }
  .key { display: inline-block; width: 10px; height: 2px; border-radius: 1px; margin-right: 5px; vertical-align: 3px; }
  .values.dim .reading { color: var(--ink-2); }
  .value { display: flex; flex-direction: column; align-items: flex-start; gap: 2px; min-width: 0; }
  .label { font-size: 9.5px; }
  .reading { color: var(--ink); white-space: nowrap; }
  .vbadge { min-height: 20px; }
  .sparkhead { margin: 0 0 -6px; font-size: 9.5px; }
  .big { font-size: 21px; font-weight: 700; letter-spacing: -0.02em; }

  .sparks { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; min-height: 52px; align-items: end; transition: opacity .2s; }
  .sparks.refreshing { opacity: .55; }
  .note { grid-column: 1 / -1; margin: 0; align-self: center; font-size: 12px; color: var(--ink-2); }

  .foot { display: flex; justify-content: space-between; gap: 8px; font-size: 11.5px; color: var(--ink-2); }
  .foot .mono { font-size: 11px; }
</style>
