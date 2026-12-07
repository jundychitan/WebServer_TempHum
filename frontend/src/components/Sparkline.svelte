<script>
  // 24 h sparkline for one quantity. A fixed time window (now-24h .. now) keeps
  // all cards comparable; gaps (no records, sensor errors) break the line.
  // The caption gives the 24 h range as text, so nothing depends on hover.
  import { fmtShortTime, fmtValue } from '../lib/format.js';

  /** @type {{ t: number[], values: (number|null)[], color: string, unit: string, label: string,
   *           bucketS: number, endS: number }} */
  let { t, values, color, unit, label, bucketS, endS } = $props();

  const HEIGHT = 34;
  const PAD = 5;          // room for the 8px end dot and its ring
  let width = $state(0);
  let hover = $state(-1);

  const startS = $derived(endS - 24 * 3600);
  const finite = $derived(values.filter((v) => v !== null && v !== undefined));
  const lo = $derived(finite.length ? Math.min(...finite) : 0);
  const hi = $derived(finite.length ? Math.max(...finite) : 1);

  const x = (ts) => PAD + ((ts - startS) / (endS - startS)) * (width - 2 * PAD);
  const y = (v) => {
    const span = hi - lo || 1;
    return HEIGHT - PAD - ((v - lo) / span) * (HEIGHT - 2 * PAD);
  };

  // Path with breaks at missing values and at gaps longer than 2 buckets
  const path = $derived.by(() => {
    if (!width) return '';
    let d = '';
    let prevT = null;
    for (let i = 0; i < t.length; i++) {
      const v = values[i];
      if (v === null || v === undefined) { prevT = null; continue; }
      const move = prevT === null || t[i] - prevT > 2 * bucketS;
      d += `${move ? 'M' : 'L'}${x(t[i]).toFixed(1)},${y(v).toFixed(1)}`;
      prevT = t[i];
    }
    return d;
  });

  const lastIdx = $derived.by(() => {
    for (let i = values.length - 1; i >= 0; i--) if (values[i] !== null && values[i] !== undefined) return i;
    return -1;
  });

  function onMove(e) {
    const r = e.currentTarget.getBoundingClientRect();
    const ts = startS + ((e.clientX - r.left - PAD) / (r.width - 2 * PAD)) * (endS - startS);
    let best = -1, bestD = Infinity;
    for (let i = 0; i < t.length; i++) {
      if (values[i] === null || values[i] === undefined) continue;
      const d = Math.abs(t[i] - ts);
      if (d < bestD) { bestD = d; best = i; }
    }
    hover = bestD <= 2 * bucketS ? best : -1;
  }
</script>

<div class="spark">
  <div class="plot" bind:clientWidth={width}>
    {#if width}
      <svg {width} height={HEIGHT} role="img"
           aria-label="{label}, last 24 hours: {fmtValue(lo)} to {fmtValue(hi)} {unit}"
           onpointermove={onMove} onpointerleave={() => (hover = -1)}>
        <path d={path} stroke={color} />
        {#if hover >= 0}
          <line class="cross" x1={x(t[hover])} x2={x(t[hover])} y1="0" y2={HEIGHT} />
          <circle cx={x(t[hover])} cy={y(values[hover])} r="4" fill={color} />
        {:else if lastIdx >= 0}
          <circle cx={x(t[lastIdx])} cy={y(values[lastIdx])} r="4" fill={color} />
        {/if}
      </svg>
    {/if}
  </div>
  <div class="caption num">
    {#if hover >= 0}
      <strong>{fmtValue(values[hover])} {unit}</strong> at {fmtShortTime(t[hover])}
    {:else}
      {fmtValue(lo)}–{fmtValue(hi)} {unit}
    {/if}
  </div>
</div>

<style>
  .spark { min-width: 0; }
  .plot { height: 34px; }
  svg { display: block; overflow: visible; touch-action: pan-y; }
  path { fill: none; stroke-width: 2; stroke-linejoin: round; stroke-linecap: round; }
  circle { stroke: var(--surface); stroke-width: 2; }
  .cross { stroke: var(--axis); stroke-width: 1; }
  .caption { font-size: 11.5px; color: var(--ink-2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .caption strong { color: var(--ink); font-weight: 600; }
</style>
