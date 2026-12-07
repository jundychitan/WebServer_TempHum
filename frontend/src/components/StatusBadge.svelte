<script>
  // Status = icon + label + tone colour (never colour alone). Text stays in ink.
  /** @type {{ info: { label: string, icon: string, tone: string }, compact?: boolean }} */
  let { info, compact = false } = $props();
</script>

<span class="badge tone-{info.tone}" class:compact>
  <span class="icon" aria-hidden="true">{info.icon}</span>{info.label}
</span>

<style>
  .badge {
    display: inline-flex; align-items: center; gap: 5px;
    height: 22px; padding: 0 8px 0 4px;
    border-radius: 11px;
    background: var(--surface-2);
    font-size: 12px; font-weight: 600; color: var(--ink);
    white-space: nowrap;
  }
  .compact { height: 20px; font-size: 11.5px; }
  .icon {
    display: inline-grid; place-items: center;
    width: 16px; height: 16px; border-radius: 50%;
    font-size: 10px; line-height: 1; color: #fff;
  }
  .tone-good .icon { background: var(--good); }
  .tone-critical .icon { background: var(--critical); }
  .tone-warning .icon { background: var(--warning); color: #0b0b0b; }
  .tone-muted .icon { background: var(--muted); }
</style>
