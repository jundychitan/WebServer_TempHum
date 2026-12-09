<script>
  // Status = icon + label + tone colour (never colour alone): a tinted,
  // bordered badge as in the reference UI.
  /** @type {{ info: { label: string, icon: string, tone: string }, compact?: boolean }} */
  let { info, compact = false } = $props();
</script>

<span class="badge tone-{info.tone}" class:compact>
  <span class="icon" aria-hidden="true">{info.icon}</span>{info.label}
</span>

<style>
  .badge {
    display: inline-flex; align-items: center; gap: 4px;
    height: 22px; padding: 0 7px 0 5px;
    border-radius: 5px; border: 1px solid;
    font-size: 11.5px; font-weight: 700;
    white-space: nowrap; line-height: 1;
  }
  .compact { height: 20px; font-size: 11px; }
  .icon { font-size: 10px; width: 11px; text-align: center; }
  .tone-good { background: var(--good-bg); color: var(--good-fg); border-color: var(--good-line); }
  .tone-critical { background: var(--crit-bg); color: var(--crit-fg); border-color: var(--crit-line); }
  .tone-warning { background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-line); }
  .tone-muted { background: var(--off-bg); color: var(--off-fg); border-color: var(--off-line); }
</style>
