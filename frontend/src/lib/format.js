// Formatting helpers. All times are shown in Philippine time (PHT, UTC+8),
// like the transmitters, whatever time zone the browser is in.
export const TZ = 'Asia/Manila';

const timeFmt = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });
const shortFmt = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, hour: '2-digit', minute: '2-digit', hour12: false });
const dateTimeFmt = new Intl.DateTimeFormat('en-CA', {
  timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hour12: false,
});
const dayFmt = new Intl.DateTimeFormat('en-GB', { timeZone: TZ, day: 'numeric', month: 'short' });

/** @param {number|string|Date} t  Date, ISO string or Unix seconds */
export function toDate(t) {
  if (t instanceof Date) return t;
  if (typeof t === 'number') return new Date(t * 1000);
  return new Date(t);
}

export const fmtTime = (t) => timeFmt.format(toDate(t));
export const fmtShortTime = (t) => shortFmt.format(toDate(t));
export const fmtDateTime = (t) => dateTimeFmt.format(toDate(t)).replace(',', '');
export const fmtDay = (t) => dayFmt.format(toDate(t));

/** "24.3" with fixed decimals, or an en dash for missing values */
export function fmtValue(v, decimals = 1) {
  return v === null || v === undefined || Number.isNaN(v) ? '–' : Number(v).toFixed(decimals);
}

/** "5 s ago", "3 min ago", "2 h ago", "4 d ago" */
export function fmtAgo(t, now = Date.now()) {
  if (!t) return 'never';
  const s = Math.max(0, Math.round((now - toDate(t).getTime()) / 1000));
  if (s < 60) return `${s} s ago`;
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return `${Math.floor(s / 86400)} d ago`;
}

export function fmtLimits(range, unit) {
  if (!range || (range.low == null && range.high == null)) return 'No limits set';
  const f = (v) => fmtValue(v, 1).replace(/\.0$/, '');
  return `Limits ${f(range.low)}–${f(range.high)} ${unit}`;
}
