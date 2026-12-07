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

// ---- PHT wall-clock values for <input type="datetime-local"> ----------------
// The Philippines has no daylight saving time, so PHT is always UTC+8.
const inputFmt = new Intl.DateTimeFormat('en-CA', {
  timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});

/** Date -> "YYYY-MM-DDTHH:MM" in PHT */
export function toPhtInput(date) {
  const p = Object.fromEntries(inputFmt.formatToParts(date).map((x) => [x.type, x.value]));
  return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
}

/** "YYYY-MM-DDTHH:MM" (PHT) -> Date */
export const fromPhtInput = (s) => new Date(`${s}:00+08:00`);

/** "2026-12-01T00:00" -> "2026-12-01 00:00" */
export const fmtPhtInput = (s) => s.replace('T', ' ');

const DAY_MS = 86_400_000;

/** Quick ranges, as PHT input strings. "to" is exclusive. */
export function rangePresets(now = new Date()) {
  const nowIn = toPhtInput(new Date(now.getTime() + 60_000));       // include the current minute
  const today = fromPhtInput(`${toPhtInput(now).slice(0, 10)}T00:00`);
  const at = (ms) => toPhtInput(new Date(ms));
  const [y, m] = toPhtInput(now).slice(0, 7).split('-').map(Number);
  const month = (yy, mm) => `${yy + Math.floor((mm - 1) / 12)}-${String(((mm - 1) % 12 + 12) % 12 + 1).padStart(2, '0')}-01T00:00`;
  return [
    { id: '24h', label: 'Last 24 h', from: at(now.getTime() - DAY_MS + 60_000), to: nowIn },
    { id: 'today', label: 'Today', from: at(today.getTime()), to: at(today.getTime() + DAY_MS) },
    { id: 'yesterday', label: 'Yesterday', from: at(today.getTime() - DAY_MS), to: at(today.getTime()) },
    { id: '7d', label: 'Last 7 days', from: at(today.getTime() - 6 * DAY_MS), to: at(today.getTime() + DAY_MS) },
    { id: 'month', label: 'This month', from: month(y, m), to: month(y, m + 1) },
    { id: 'lastmonth', label: 'Last month', from: month(y, m - 1), to: month(y, m) },
  ];
}

/** 12345 -> "12,345" */
export const fmtInt = (n) => (n ?? 0).toLocaleString('en-US');
