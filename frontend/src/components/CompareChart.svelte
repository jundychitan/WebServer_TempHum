<script>
  // One quantity for several sensors (uPlot), one line each. Colours follow the
  // sensor (categorical slots kept while it stays selected), a legend names
  // every line and the tooltip lists all sensors at the cursor. Limit lines are
  // drawn only when every sensor shares the same limits.
  import uPlot from 'uplot';
  import 'uplot/dist/uPlot.min.css';
  import { fmtDateTime, fmtValue } from '../lib/format.js';
  import { axes, bucketLabel, css, limitDrawer, tzDate, yRangeWith } from '../lib/chart.js';
  import { theme } from '../lib/theme.svelte.js';

  /** @type {{ title: string, unit: string, t: number[],
   *           series: { id: number, name: string, colorVar: string, values: (number|null)[] }[],
   *           limits?: {low: number|null, high: number|null} | null, limitsNote?: string,
   *           startS: number, endS: number, bucketS: number, syncKey: string, dimmed?: boolean }} */
  let { title, unit, t, series, limits = null, limitsNote = '', startS, endS, bucketS, syncKey, dimmed = false } = $props();

  const HEIGHT = 280;
  let el = $state();
  let width = $state(0);
  let tip = $state(null);        // { left, flip, time, rows: [{name, colorVar, value}] }

  const hasData = $derived(series.some((s) => s.values.some((v) => v !== null && v !== undefined)));

  /** Break the lines where no sensor has data for more than ~2 buckets */
  function withGaps() {
    const T = [], cols = series.map(() => []);
    for (let i = 0; i < t.length; i++) {
      if (i > 0 && t[i] - t[i - 1] > 2.5 * bucketS) {
        T.push(t[i - 1] + bucketS);
        cols.forEach((c) => c.push(null));
      }
      T.push(t[i]);
      series.forEach((s, k) => cols[k].push(s.values[i]));
    }
    return [T, ...cols];
  }

  function onCursor(u) {
    const i = u.cursor.idx;
    if (i === null || i === undefined) { tip = null; return; }
    const rows = series.map((s, k) => ({ name: s.name, colorVar: s.colorVar, value: u.data[k + 1][i] }));
    if (rows.every((r) => r.value === null || r.value === undefined)) { tip = null; return; }
    const left = u.valToPos(u.data[0][i], 'x');
    tip = {
      left: left + u.bbox.left / devicePixelRatio,
      flip: left > u.bbox.width / devicePixelRatio - 220,
      time: fmtDateTime(u.data[0][i]),
      rows,
    };
  }

  $effect(() => {
    if (!width || !hasData) return;
    void theme.dark;
    const surface = css('--surface');
    const data = /** @type {uPlot.AlignedData} */ (withGaps());
    const opts = /** @type {uPlot.Options} */ ({
      width, height: HEIGHT,
      tzDate,
      legend: { show: false },
      cursor: { sync: { key: syncKey }, y: false, points: { size: 8, width: 2, stroke: surface } },
      scales: { x: { time: true, range: [startS, endS] }, y: { range: yRangeWith(limits) } },
      axes: axes((endS - startS) / 86400),
      series: [
        {},
        ...series.map((s) => {
          const color = css(s.colorVar);
          return { label: s.name, stroke: color, width: 2, spanGaps: false,
                   points: { show: false, fill: color } };
        }),
      ],
      hooks: { draw: [limitDrawer(limits, unit)], setCursor: [onCursor] },
    });
    const u = new uPlot(opts, data, el);
    return () => { u.destroy(); tip = null; };
  });
</script>

<figure class="chart" class:dimmed>
  <figcaption>
    <strong>{title}</strong> <span class="unit">({unit})</span>
    <span class="sub">{bucketLabel(bucketS)}{limitsNote ? ` · ${limitsNote}` : ''}</span>
  </figcaption>
  {#if series.length > 1}
    <ul class="legend" aria-label="Sensors">
      {#each series as s (s.id)}
        <li><i style="background: var({s.colorVar})" aria-hidden="true"></i>{s.name}</li>
      {/each}
    </ul>
  {/if}
  <div class="plot" bind:clientWidth={width}>
    {#if hasData}
      <div bind:this={el} role="img"
           aria-label="{title} in {unit} for {series.map((s) => s.name).join(', ')}, {fmtDateTime(startS)} to {fmtDateTime(endS)} PHT. Values are listed in the Table and Summary tabs."></div>
      {#if tip}
        <div class="tip" class:flip={tip.flip} style="left: {tip.left}px">
          <div class="tt num">{tip.time} PHT</div>
          {#each tip.rows as r}
            <div class="tr num"><i style="background: var({r.colorVar})" aria-hidden="true"></i>
              <span class="tn">{r.name}</span><strong>{fmtValue(r.value, 2)}</strong></div>
          {/each}
        </div>
      {/if}
    {:else}
      <div class="nodata" style="height: {HEIGHT}px">No saved readings in this period</div>
    {/if}
  </div>
</figure>

<style>
  .chart {
    margin: 0; padding: 14px 16px 8px; min-width: 0;
    background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
    transition: opacity .2s;
  }
  .chart.dimmed { opacity: .55; }
  figcaption { display: flex; align-items: baseline; flex-wrap: wrap; gap: 6px; margin-bottom: 6px; }
  .unit { color: var(--ink-2); }
  .sub { margin-left: auto; font-size: 12px; color: var(--ink-2); }

  .legend { display: flex; flex-wrap: wrap; gap: 4px 14px; margin: 0 0 8px; padding: 0; list-style: none; font-size: 12.5px; }
  .legend li { display: inline-flex; align-items: center; gap: 6px; }
  .legend i, .tr i { display: inline-block; width: 14px; height: 3px; border-radius: 2px; flex: none; }

  .plot { position: relative; min-width: 0; }
  .nodata { display: grid; place-items: center; color: var(--ink-2); border: 1px dashed var(--axis); border-radius: 8px; }

  .tip {
    position: absolute; z-index: 2; top: 8px; pointer-events: none;
    transform: translateX(14px);
    padding: 6px 10px; border-radius: 8px; min-width: 170px;
    background: var(--surface); border: 1px solid var(--border);
    box-shadow: 0 4px 14px rgba(0,0,0,.12);
    white-space: nowrap; font-size: 12px;
  }
  .tip.flip { transform: translateX(calc(-100% - 14px)); }
  .tt { color: var(--ink-2); margin-bottom: 3px; }
  .tr { display: flex; align-items: center; gap: 6px; line-height: 1.6; }
  .tn { flex: 1; color: var(--ink-2); }
  .tr strong { font-weight: 600; }
</style>
