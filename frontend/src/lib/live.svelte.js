// Live state of all sensors, fed by the backend WebSocket (/ws/live).
// The server sends a full snapshot on connect, then one message per reading
// or status change (~7 messages/s for 72 sensors at a 10 s interval).
// Updates are applied once per animation frame, so bursts cost one render.
import { SvelteMap } from 'svelte/reactivity';

export const sensors = new SvelteMap();          // mac -> sensor object
export const live = $state({ connected: false, everConnected: false, now: Date.now() });

/** Listeners for readings (the detail view refreshes its graph on records) */
const readingListeners = new Set();
export function onReading(fn) {
  readingListeners.add(fn);
  return () => readingListeners.delete(fn);
}

let pending = new Map();
let frame = 0;

function flush() {
  frame = 0;
  for (const [mac, s] of pending) sensors.set(mac, s);
  pending = new Map();
}

function queue(sensor) {
  const prev = pending.get(sensor.mac) ?? sensors.get(sensor.mac);
  pending.set(sensor.mac, prev ? { ...prev, ...sensor } : sensor);
  if (!frame) frame = requestAnimationFrame(flush);
}

function handle(msg) {
  if (msg.type === 'snapshot') {
    pending = new Map();
    sensors.clear();
    for (const g of msg.groups) for (const s of g.sensors) sensors.set(s.mac, s);
  } else if (msg.type === 'reading') {
    queue(msg.sensor);
    for (const fn of readingListeners) fn(msg.sensor);
  } else if (msg.type === 'status') {
    const s = pending.get(msg.mac) ?? sensors.get(msg.mac);
    if (s) queue({ ...s, connection: msg.connection });
  }
}

let retry = 1000;
let socket = null;
let retryTimer = 0;
let running = false;

function connect() {
  const ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/live`);
  socket = ws;
  ws.onopen = () => { live.connected = true; live.everConnected = true; retry = 1000; };
  ws.onmessage = (ev) => handle(JSON.parse(ev.data));
  ws.onclose = () => {
    if (socket !== ws) return;
    live.connected = false;
    if (!running) return;
    // A refused handshake may mean the session ended: let the app re-check
    onDisconnect?.();
    retryTimer = setTimeout(connect, retry);
    retry = Math.min(retry * 2, 30000);
  };
}

/** @type {(() => void) | null} */
let onDisconnect = null;

// Clock for "updated 5 s ago" and stale detection
setInterval(() => { live.now = Date.now(); }, 5000);

/** Open the live feed (after sign-in). `disconnected` runs on every drop. */
export function startLive(disconnected = null) {
  if (running) return;
  running = true;
  onDisconnect = disconnected;
  retry = 1000;
  connect();
}

/** Close the live feed and forget all sensors (at sign-out). */
export function stopLive() {
  running = false;
  clearTimeout(retryTimer);
  const ws = socket;
  socket = null;
  ws?.close();
  live.connected = false;
  live.everConnected = false;
  pending = new Map();
  sensors.clear();
}
