// Shared uPlot helpers for the detail charts and the comparison charts: PHT
// time axis, recessive grid, true-value y labels, labelled limit lines.
import uPlot from 'uplot';
import { TZ, fmtDay, fmtShortTime, fmtValue } from './format.js';

export const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

export function alpha(hex, a) {
  const n = parseInt(hex.slice(1), 16);
  return `rgba(${(n >> 16) & 255}, ${(n >> 8) & 255}, ${n & 255}, ${a})`;
}

export const tzDate = (ts) => uPlot.tzDate(new Date(ts * 1e3), TZ);

// Tick labels in PHT: "14:00" (date added under midnight) for short ranges,
// "7 Dec" for long ones
export function xTicks(splits, spanDays) {
  return splits.map((ts, i) => {
    if (spanDays > 2) return fmtDay(ts);
    const time = fmtShortTime(ts);
    return time === '00:00' || i === 0 ? `${time}\n${fmtDay(ts)}` : time;
  });
}

/** x and y axes with the theme's ink and grid colours */
export function axes(spanDays) {
  const ink2 = css('--ink-2'), grid = css('--grid'), font = `12px ${css('--font')}`;
  const axis = { stroke: ink2, font, grid: { stroke: grid, width: 1 }, ticks: { stroke: grid, width: 1, size: 4 } };
  return [
    { ...axis, size: 44, values: (u, splits) => xTicks(splits, spanDays) },
    { ...axis, size: 48, incrs: [0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100],
      values: (u, vals) => vals.map((x) => (Number.isInteger(+x.toFixed(6)) ? String(Math.round(x)) : x.toFixed(1))) },
  ];
}

/** y range covering the data and the limits, with a little air */
export function yRangeWith(limits) {
  /** @returns {[number, number]} */
  return (u, dmin, dmax) => {
    let lo = dmin, hi = dmax;
    for (const l of [limits?.low, limits?.high]) {
      if (l === null || l === undefined) continue;
      lo = lo === null ? l : Math.min(lo, l);
      hi = hi === null ? l : Math.max(hi, l);
    }
    if (lo === null || hi === null) return [0, 1];
    const pad = Math.max((hi - lo) * 0.08, 0.5);
    return [Math.floor(lo - pad), Math.ceil(hi + pad)];
  };
}

/** Draw hook: thin dashed limit lines in secondary ink, labelled at the right edge */
export function limitDrawer(limits, unit) {
  return (u) => {
    if (!limits) return;
    const { ctx } = u;
    const { left, top, width: w, height: h } = u.bbox;
    const pr = devicePixelRatio || 1;
    ctx.save();
    ctx.strokeStyle = css('--ink-2');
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
  };
}

/** "5 min averages", "3 h averages" */
export function bucketLabel(bucketS) {
  const min = Math.round(bucketS / 60);
  return min >= 60 ? `${bucketS / 3600} h averages` : `${min} min averages`;
}
