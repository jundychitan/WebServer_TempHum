<script>
  // One quantity over time (uPlot). Single series, so the title names it and no
  // legend box is drawn. Limits are labelled reference lines; for averaged
  // (bucketed) data a 10% wash shows the min–max range of each bucket.
  // Times are PHT. The crosshair snaps to the nearest reading and is synced
  // between the temperature and humidity charts (same syncKey).
  import uPlot from 'uplot';
  import 'uplot/dist/uPlot.min.css';
  import { TZ, fmtDateTime, fmtDay, fmtShortTime, fmtValue } from '../lib/format.js';

  /** @type {{ title: string, unit: string, colorVar: string, t: number[], v: (number|null)[],
   *           vMin?: (number|null)[], vMax?: (number|null)[], limits?: {low: number|null, high: number|null},
   *           startS: number, endS: number, bucketS: number|null, syncKey: string, dimmed?: boolean }} */
  let { title, unit, colorVar, t, v, vMin = null, vMax = null, limits = null,
        startS, endS, bucketS, syncKey, dimmed = false } = $props();

  const HEIGHT = 250;
  let el = $state();
  let width = $state(0);
  let dark = $state(matchMedia('(prefers-color-scheme: dark)').matches);
  let tip = $state(null);     // { left, top, flip, time, value, min, max }

  $effect(() => {
    const mq = matchMedia('(prefers-color-scheme: dark)');
    const on = (e) => (dark = e.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  });

  const hasData = $derived(v.some((x) => x !== null && x !== undefined));

  /** Insert nulls where readings are missing for longer than ~2 steps */
  function withGaps() {
    const step = bucketS ?? medianStep(t);
    const T = [], V = [], MIN = [], MAX = [];
    for (let i = 0; i < t.length; i++) {
      if (i > 0 && t[i] - t[i - 1] > 2.5 * step) {
        T.push(t[i - 1] + step); V.push(null); MIN.push(null); MAX.push(null);
      }
      T.push(t[i]); V.push(v[i]); MIN.push(vMin ? vMin[i] : null); MAX.push(vMax ? vMax[i] : null);
    }
    return vMin ? [T, V, MIN, MAX] : [T, V];
  }

  function medianStep(ts) {
    if (ts.length < 3) return 300;
    const d = [];
    for (let i = 1; i < ts.length; i++) d.push(ts[i] - ts[i - 1]);
    d.sort((a, b) => a - b);
    return d[Math.floor(d.length / 2)] || 300;
  }

  // Tick labels in PHT: "14:00" (date added under midnight) for short ranges,
  // "7 Dec" for long ones
  function xTicks(splits, spanDays) {
    return splits.map((ts, i) => {
      if (spanDays > 2) return fmtDay(ts);
      const time = fmtShortTime(ts);
      return time === '00:00' || i === 0 ? `${time}\n${fmtDay(ts)}` : time;
    });
  }

  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  function alpha(hex, a) {
    const n = parseInt(hex.slice(1), 16);
    return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
  }

  // Limit lines: thin, dashed, secondary ink, labelled at the right edge
  function drawLimits(u) {
    if (!limits) return;
    const { ctx } = u;
    const { left, top, width: w, height: h } = u.bbox;
    const pr = devicePixelRatio || 1;
    ctx.save();
    ctx.strokeStyle = css('--ink-2');
    ctx.fillStyle = css('--ink-2');
    ctx.lineWidth = pr;
    ctx.setLineDash([4 * pr, 4 * pr]);
    ctx.font = `${11 * pr}px ${css('--font')}`;
    ctx.textAlign = 'right';
    for (const [key, name] of [['high', 'High'], ['low', 'Low']]) {
      const val = limits[key];
      if (val === null || val === undefined) continue;
      const y = Math.round(u.valToPos(val, 'y', true)) + 0.5;
      if (y < top || y > top + h) continue;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(left + w, y); ctx.stroke();
      const text = `${name} ${fmtValue(val, 1).replace(/\.0$/, '')} ${unit}`;
      const tw = ctx.measureText(text).width;
      const tx = left + w - 4 * pr;
      const ty = key === 'high' ? y - 3 * pr : y + 3 * pr;
      ctx.textBaseline = key === 'high' ? 'bottom' : 'top';
      ctx.fillStyle = css('--surface');
      ctx.fillRect(tx - tw - 4 * pr, key === 'high' ? ty - 13 * pr : ty - 1 * pr, tw + 8 * pr, 14 * pr);
      ctx.fillStyle = css('--ink-2');
      ctx.fillText(text, tx, ty);
    }
    ctx.restore();
  }

  // y range: data plus limits, with a little air
  /** @returns {[number, number]} */
  function yRange(u, dmin, dmax) {
    let lo = dmin, hi = dmax;
    for (const l of [limits?.low, limits?.high]) {
      if (l === null || l === undefined) continue;
      lo = lo === null ? l : Math.min(lo, l);
      hi = hi === null ? l : Math.max(hi, l);
    }
    if (lo === null || hi === null) return [0, 1];
    const pad = Math.max((hi - lo) * 0.08, 0.5);
    return [Math.floor(lo - pad), Math.ceil(hi + pad)];
  }

  function onCursor(u) {
    const i = u.cursor.idx;
    if (i === null || i === undefined || u.data[1][i] === null || u.data[1][i] === undefined) { tip = null; return; }
    const left = u.valToPos(u.data[0][i], 'x');
    const top = u.valToPos(u.data[1][i], 'y');
    tip = {
      left: left + u.bbox.left / devicePixelRatio,
      top: top + u.bbox.top / devicePixelRatio,
      flip: left > u.bbox.width / devicePixelRatio - 170,
      time: fmtDateTime(u.data[0][i]),
      value: fmtValue(u.data[1][i], 2),
      min: vMin ? fmtValue(u.data[2][i], 2) : null,
      max: vMin ? fmtValue(u.data[3][i], 2) : null,
    };
  }

  $effect(() => {
    if (!width || !hasData) return;
    void dark;                                   // rebuild with the other palette when the theme changes
    const color = css(colorVar);
    const ink2 = css('--ink-2'), grid = css('--grid'), font = `12px ${css('--font')}`;
    const data = /** @type {uPlot.AlignedData} */ (withGaps());
    const spanDays = (endS - startS) / 86400;

    const axis = { stroke: ink2, font, grid: { stroke: grid, width: 1 }, ticks: { stroke: grid, width: 1, size: 4 } };
    const opts = /** @type {uPlot.Options} */ ({
      width, height: HEIGHT,
      tzDate: (ts) => uPlot.tzDate(new Date(ts * 1e3), TZ),
      legend: { show: false },
      cursor: {
        sync: { key: syncKey },
        y: false,
        points: { size: 8, width: 2, stroke: css('--surface'), fill: color },
      },
      scales: { x: { time: true, range: [startS, endS] }, y: { range: yRange } },
      axes: [
        { ...axis, size: 44, values: (u, splits) => xTicks(splits, spanDays) },
        { ...axis, size: 48, incrs: [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100],
          values: (u, vals) => vals.map((x) => (Number.isInteger(+x.toFixed(6)) ? String(Math.round(x)) : x.toFixed(1))) },
      ],
      series: [
        {},
        { label: title, stroke: color, width: 2, spanGaps: false,
          points: { show: (u) => u.data[0].length <= 80, size: 6, stroke: color, fill: css('--surface') } },
        ...(vMin ? [
          { label: 'min', stroke: 'transparent', width: 0, points: { show: false } },
          { label: 'max', stroke: 'transparent', width: 0, points: { show: false } },
        ] : []),
      ],
      bands: vMin ? [{ series: /** @type {[number, number]} */ ([3, 2]), fill: alpha(color, 0.12) }] : [],
      hooks: { draw: [drawLimits], setCursor: [onCursor] },
    });
    const u = new uPlot(opts, data, el);
    return () => { u.destroy(); tip = null; };
  });
</script>

<figure class="chart" class:dimmed>
  <figcaption>
    <span class="key" style="background: var({colorVar})" aria-hidden="true"></span>
    <strong>{title}</strong> <span class="unit">({unit})</span>
    <span class="sub">{bucketS ? `${Math.round(bucketS / 60) >= 60 ? `${bucketS / 3600} h` : `${Math.round(bucketS / 60)} min`} averages, band shows min–max` : 'Saved readings'}</span>
  </figcaption>
  <div class="plot" bind:clientWidth={width}>
    {#if hasData}
      <div bind:this={el} role="img" aria-label="{title} in {unit}, {fmtDateTime(startS)} to {fmtDateTime(endS)} PHT. Values are listed in the data table."></div>
      {#if tip}
        <div class="tip" class:flip={tip.flip} style="left: {tip.left}px; top: {tip.top}px">
          <div class="tv num"><strong>{tip.value}</strong> {unit}</div>
          {#if tip.min !== null}<div class="tr num">min {tip.min} · max {tip.max}</div>{/if}
          <div class="tt num">{tip.time} PHT</div>
        </div>
      {/if}
    {:else}
      <div class="nodata" style="height: {HEIGHT}px">No saved readings in this period</div>
    {/if}
  </div>
</figure>

<style>
  .chart {
    margin: 0; padding: 14px 16px 8px;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    transition: opacity .2s;
  }
  .chart.dimmed { opacity: .55; }
  figcaption { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px; margin-bottom: 8px; }
  .key { display: inline-block; width: 14px; height: 2px; border-radius: 1px; align-self: center; }
  .unit { color: var(--ink-2); }
  .sub { margin-left: auto; font-size: 12px; color: var(--ink-2); }
  .plot { position: relative; min-width: 0; }
  .nodata { display: grid; place-items: center; color: var(--ink-2); border: 1px dashed var(--axis); border-radius: 8px; }

  .tip {
    position: absolute; z-index: 2; pointer-events: none;
    transform: translate(12px, -50%);
    padding: 6px 10px; border-radius: 8px;
    background: var(--surface); border: 1px solid var(--border);
    box-shadow: 0 4px 14px rgba(0,0,0,.12);
    white-space: nowrap; font-size: 12px;
  }
  .tip.flip { transform: translate(calc(-100% - 12px), -50%); }
  .tv { font-size: 13px; }
  .tv strong { font-size: 15px; }
  .tr, .tt { color: var(--ink-2); }

  /* uPlot's own stylesheet sets fonts; keep ours */
  :global(.uplot), :global(.uplot *) { font-family: var(--font); }
</style>
