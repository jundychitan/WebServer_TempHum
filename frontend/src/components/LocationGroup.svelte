<script>
  // One location: collapsible header with counts, and a grid of sensor cards.
  // Sparklines (one request per location) load only when the group is open and
  // on screen, and refresh every 5 minutes while it stays visible.
  import SensorCard from './SensorCard.svelte';
  import StatusBadge from './StatusBadge.svelte';
  import { fetchSparklines } from '../lib/api.js';
  import { STATE_INFO, sensorState } from '../lib/status.js';
  import { live } from '../lib/live.svelte.js';

  /** @type {{ name: string, locationId: number|null, sensors: any[], open: boolean, ontoggle: () => void }} */
  let { name, locationId, sensors, open, ontoggle } = $props();

  const REFRESH_MS = 5 * 60 * 1000;
  let section = $state();
  let visible = $state(false);
  let sparks = $state(null);              // { sensors: {id: {...}}, bucket_s }
  /** @type {'idle'|'loading'|'ready'|'error'} */
  let sparkState = $state('idle');
  let endS = $state(Math.floor(Date.now() / 1000));
  let lastLoad = 0;
  const headId = $derived(`loc-${String(locationId ?? name).replace(/[^A-Za-z0-9_-]+/g, '-')}`);

  const counts = $derived.by(() => {
    const c = { alarm: 0, error: 0, down: 0 };
    for (const s of sensors) {
      const st = sensorState(s, live.now);
      if (st === 'alarm') c.alarm++;
      else if (st === 'error') c.error++;
      else if (st === 'offline' || st === 'stale') c.down++;
    }
    return c;
  });

  $effect(() => {
    const io = new IntersectionObserver(([e]) => { visible = e.isIntersecting; }, { rootMargin: '300px' });
    io.observe(section);
    return () => io.disconnect();
  });

  async function load() {
    if (locationId == null) { sparkState = 'ready'; return; }
    sparkState = 'loading';
    lastLoad = Date.now();
    try {
      const r = await fetchSparklines(locationId);
      sparks = r;
      endS = Math.floor(Date.now() / 1000);
      sparkState = 'ready';
    } catch {
      sparkState = sparks ? 'ready' : 'error';
    }
  }

  // Load when opened and visible; then refresh on a timer while still visible
  $effect(() => {
    if (!open || !visible) return;
    if (lastLoad === 0 || Date.now() - lastLoad > REFRESH_MS) load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  });
</script>

<section bind:this={section} class="group" aria-labelledby={headId}>
  <h2 id={headId}>
    <button class="head" aria-expanded={open} onclick={ontoggle}>
      <span class="chev" class:open aria-hidden="true">›</span>
      <span class="title">{name}</span>
      <span class="meta">
        {sensors.length} sensor{sensors.length === 1 ? '' : 's'}
        {#if counts.alarm}<StatusBadge compact info={{ ...STATE_INFO.alarm, label: `${counts.alarm} alarm${counts.alarm === 1 ? '' : 's'}` }} />{/if}
        {#if counts.error}<StatusBadge compact info={{ ...STATE_INFO.error, label: `${counts.error} error${counts.error === 1 ? '' : 's'}` }} />{/if}
        {#if counts.down}<StatusBadge compact info={{ ...STATE_INFO.offline, label: `${counts.down} offline / no data` }} />{/if}
      </span>
    </button>
  </h2>

  {#if open}
    <div class="grid">
      {#each sensors as s (s.mac)}
        <SensorCard sensor={s} spark={s.sensor_id != null ? sparks?.sensors?.[s.sensor_id] : null}
                    {sparkState} {endS} bucketS={sparks?.bucket_s ?? 900} />
      {/each}
    </div>
  {/if}
</section>

<style>
  .group { margin-bottom: 18px; content-visibility: auto; contain-intrinsic-size: auto 420px; }
  h2 { margin: 0 0 10px; font-size: inherit; }
  .head {
    display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
    width: 100%; padding: 6px 4px;
    border: 0; background: none; cursor: pointer; text-align: left;
  }
  .head:hover .title { text-decoration: underline; text-underline-offset: 3px; }
  .chev { display: inline-block; width: 12px; font-size: 18px; line-height: 1; color: var(--ink-2); transition: transform .15s; }
  .chev.open { transform: rotate(90deg); }
  .title { font-size: 16px; font-weight: 700; }
  .meta { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 12.5px; color: var(--ink-2); font-weight: 400; }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 12px;
  }
</style>
