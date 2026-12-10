<script>
  // A sensor's IP address. For roles that may change settings it links to the
  // device's own web page (new tab); for read-only roles it is plain text.
  import { can } from '../lib/auth.svelte.js';

  /** @type {{ ip: string|null|undefined, label?: string, button?: boolean }} */
  let { ip, label = '', button = false } = $props();
  const valid = $derived(!!ip && /^[0-9a-fA-F.:]+$/.test(ip));
  // IPv6 addresses need brackets in a URL
  const href = $derived(valid ? `http://${ip.includes(':') ? `[${ip}]` : ip}/` : undefined);
</script>

{#if !ip}
  {#if !button}<span class="none">No IP yet</span>{/if}
{:else if valid && can('sensors.edit')}
  <a class:btn={button} class:ip={!button} {href} target="_blank" rel="noopener noreferrer"
     title="Open the device's web page (settings) in a new tab. Works from the sensors' network."
     onclick={(e) => e.stopPropagation()}>{label || ip}<span class="ext" aria-hidden="true">↗</span><span class="visually-hidden"> (opens in a new tab)</span></a>
{:else if !button}
  <span class="mono plain">{ip}</span>
{/if}

<style>
  .ip { font-family: var(--mono); color: var(--accent); text-decoration: none; position: relative; z-index: 1; }
  .ip:hover { text-decoration: underline; }
  .btn { display: inline-flex; align-items: center; text-decoration: none; }
  .ext { margin-left: 3px; font-size: .9em; }
  .plain { font-family: var(--mono); }
  .none { color: var(--ink-2); }
</style>
