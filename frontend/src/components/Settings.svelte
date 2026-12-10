<script>
  // Sensor settings (System Admin, Facilities Manager).
  // Portal-side: which sensors show on the dashboard, and the names shown for
  // locations. Device-side settings (limits, intervals, name, location) are
  // changed on each transmitter's own web page, linked from its IP address.
  import DeviceLink from './DeviceLink.svelte';
  import StatusBadge from './StatusBadge.svelte';
  import { fetchAllSensors, fetchLocations, renameLocation, setSensorEnabled } from '../lib/api.js';
  import { compareText } from '../lib/status.js';
  import { fmtAgo, fmtLimits } from '../lib/format.js';
  import { live } from '../lib/live.svelte.js';
  import { sensorHref } from '../lib/router.svelte.js';

  let locations = $state([]);
  let sensorRows = $state([]);
  let loadError = $state('');
  let msg = $state('');
  let msgError = $state(false);
  /** @type {Record<number, string>} */
  let names = $state({});
  let query = $state('');
  let busy = $state(/** @type {number|null} */ (null));

  async function load() {
    try {
      const [l, s] = await Promise.all([fetchLocations(), fetchAllSensors()]);
      locations = l;
      sensorRows = s;
      names = Object.fromEntries(l.map((x) => [x.id, x.display_name === x.name ? '' : x.display_name]));
      loadError = '';
    } catch (e) { loadError = e.message; }
  }
  $effect(() => { load(); });

  const say = (text, isError = false) => { msg = text; msgError = isError; };

  async function saveName(e, loc) {
    e.preventDefault();
    try {
      const r = await renameLocation(loc.id, names[loc.id] || null);
      say(`Location "${loc.name}" is now shown as "${r.display_name}".`);
      await load();
    } catch (err) { say(err.message, true); }
  }

  async function toggle(s) {
    busy = s.id;
    try {
      await setSensorEnabled(s.id, !s.enabled);
      say(`${s.display_name} is now ${s.enabled ? 'hidden from' : 'shown on'} the dashboard.`);
      await load();
    } catch (err) { say(err.message, true); }
    finally { busy = null; }
  }

  const shown = $derived(sensorRows
    .filter((s) => {
      const q = query.trim().toLowerCase();
      return !q || [s.display_name, s.mac, s.location, s.ip].some((v) => v && String(v).toLowerCase().includes(q));
    })
    .sort((a, b) => compareText(a.location, b.location) || compareText(a.display_name, b.display_name)));
  const hiddenCount = $derived(sensorRows.filter((s) => !s.enabled).length);
</script>

<div class="panel intro">
  <strong>Device settings</strong> (alarm limits, read and save intervals, sensor name, location) are stored on
  each transmitter. Click a sensor's IP address to open its own web page in a new tab and change them there;
  the portal shows the new values with the next reading. The IP links work from a computer on the sensors' network.
</div>

{#if msg}<p class="msg" class:error={msgError} role={msgError ? 'alert' : 'status'}>{msg}</p>{/if}
{#if loadError}<p class="msg error" role="alert">Could not load settings: {loadError}</p>{/if}

<section class="panel tablewrap" aria-labelledby="loc-h">
  <h2 id="loc-h">Location names <span class="count mono">{locations.length}</span></h2>
  <p class="lead">The name the devices send stays the same; the portal, graphs and reports show your name instead.</p>
  <table class="data">
    <thead><tr><th>Name sent by devices</th><th>Shown as</th><th class="right">Sensors</th></tr></thead>
    <tbody>
      {#each locations as l (l.id)}
        <tr>
          <td>{l.name}</td>
          <td>
            <form class="inline" onsubmit={(e) => saveName(e, l)}>
              <label class="visually-hidden" for="loc-{l.id}">Name shown for {l.name}</label>
              <input id="loc-{l.id}" class="control small" maxlength="64" placeholder={l.name} bind:value={names[l.id]} />
              <button class="btn small" disabled={(names[l.id] || '') === (l.display_name === l.name ? '' : l.display_name)}>Save</button>
            </form>
          </td>
          <td class="right mono">{l.sensor_count}</td>
        </tr>
      {/each}
    </tbody>
  </table>
</section>

<section class="panel tablewrap" aria-labelledby="sen-h">
  <div class="head">
    <h2 id="sen-h">Sensors <span class="count mono">{sensorRows.length}</span>
      {#if hiddenCount}<span class="muted">· {hiddenCount} hidden</span>{/if}</h2>
    <input class="control small search" type="search" placeholder="Search name, MAC, location or IP" bind:value={query}
           aria-label="Search sensors" />
  </div>
  <p class="lead">Hide transmitters that were removed or replaced. Their saved readings stay available in Data export.</p>
  <table class="data">
    <thead><tr><th>Sensor</th><th>Location</th><th>IP address (device page)</th><th>Limits on device</th>
               <th>Last seen</th><th class="right">On dashboard</th></tr></thead>
    <tbody>
      {#each shown as s (s.id)}
        <tr class:hidden-row={!s.enabled}>
          <td><a href={sensorHref(s.id)}>{s.display_name}</a><span class="sub mono">{s.mac}</span></td>
          <td>{s.location}</td>
          <td><DeviceLink ip={s.ip} /></td>
          <td class="muted small">{fmtLimits({ low: s.temp_low, high: s.temp_high }, '°C')}<br />
            {fmtLimits({ low: s.hum_low, high: s.hum_high }, '%RH')}</td>
          <td class="muted">{s.last_seen ? fmtAgo(s.last_seen, live.now) : '–'}</td>
          <td class="right">
            <button class="btn small" class:primary={!s.enabled} disabled={busy === s.id} onclick={() => toggle(s)}
                    aria-label="{s.enabled ? 'Hide' : 'Show'} {s.display_name}">
              {s.enabled ? 'Hide' : 'Show'}</button>
            {#if !s.enabled}<StatusBadge compact info={{ label: 'Hidden', icon: '○', tone: 'muted' }} />{/if}
          </td>
        </tr>
      {:else}
        <tr><td colspan="6" class="muted">No sensors{query ? ' match' : ' yet'}.</td></tr>
      {/each}
    </tbody>
  </table>
</section>

<style>
  .intro { margin-bottom: 14px; font-size: 13.5px; line-height: 1.5; border-left: 3px solid var(--accent); }
  .tablewrap { padding: 14px 0 0; overflow-x: auto; margin-bottom: 16px; }
  .head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 0 16px; }
  h2 { margin: 0; font-size: 15px; font-weight: 700; display: flex; align-items: center; gap: 8px; }
  .tablewrap > h2 { padding: 0 16px; }
  .lead { margin: 4px 16px 10px; font-size: 12.5px; color: var(--ink-2); }
  .count { font-size: 11px; padding: 1px 7px; border-radius: 9px; background: var(--surface-2); border: 1px solid var(--border); color: var(--ink-2); }
  .search { width: 280px; max-width: 100%; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 8px 12px; text-align: left; border-bottom: 1px solid var(--grid); white-space: nowrap; vertical-align: middle; }
  th:first-child, td:first-child { padding-left: 16px; }
  th:last-child, td:last-child { padding-right: 16px; }
  .right { text-align: right; }
  td a { color: var(--ink); font-weight: 600; text-decoration: none; }
  td a:hover { color: var(--accent); text-decoration: underline; }
  .sub { display: block; font-size: 11px; color: var(--ink-2); }
  .muted { color: var(--ink-2); font-weight: 400; }
  .small { font-size: 12px; }
  .hidden-row td { background: var(--surface-2); }
  .inline { display: flex; gap: 6px; }
  .inline input { width: 220px; }
  .btn.small { height: 28px; padding: 0 10px; font-size: 12px; }
  .control.small { height: 30px; font-size: 13px; }
  .msg { margin: 0 0 12px; padding: 8px 12px; border-radius: 8px; font-size: 13px;
         background: var(--good-bg); color: var(--good-fg); border: 1px solid var(--good-line); }
  .msg.error { background: var(--crit-bg); color: var(--crit-fg); border-color: var(--crit-line); }
</style>
