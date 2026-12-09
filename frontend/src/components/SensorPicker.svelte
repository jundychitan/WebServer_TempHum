<script>
  // Choose sensors for the export page, grouped by location. A location's box
  // ticks all of its sensors. Nothing ticked means "all sensors".
  import { compareText } from '../lib/status.js';

  /** @type {{ sensors: any[], selected: number[] }} */
  let { sensors, selected = $bindable([]) } = $props();

  let open = $state(false);
  let query = $state('');

  const chosen = $derived(new Set(selected));

  const groups = $derived.by(() => {
    const q = query.trim().toLowerCase();
    const m = new Map();
    for (const s of sensors) {
      if (q && ![s.display_name, s.mac, s.location, s.device_id].some((v) => v && String(v).toLowerCase().includes(q))) continue;
      const loc = s.location || 'Unassigned';
      if (!m.has(loc)) m.set(loc, []);
      m.get(loc).push(s);
    }
    for (const list of m.values()) list.sort((a, b) => compareText(a.display_name, b.display_name));
    return [...m.entries()].sort(([a], [b]) => compareText(a, b));
  });

  const summary = $derived.by(() => {
    if (selected.length === 0 || selected.length === sensors.length) return `All sensors (${sensors.length})`;
    const names = sensors.filter((s) => chosen.has(s.id)).map((s) => s.display_name);
    return names.length <= 2 ? names.join(', ') : `${names.length} sensors`;
  });

  function toggle(id) {
    selected = chosen.has(id) ? selected.filter((x) => x !== id) : [...selected, id];
  }

  function toggleGroup(list) {
    const ids = list.map((s) => s.id);
    const all = ids.every((id) => chosen.has(id));
    selected = all ? selected.filter((x) => !ids.includes(x)) : [...new Set([...selected, ...ids])];
  }

  // Svelte action: a checkbox's "indeterminate" state is a property, not an attribute
  function indeterminate(node, value) {
    node.indeterminate = value;
    return { update: (v) => (node.indeterminate = v) };
  }
</script>

<div class="picker">
  <button class="control trigger" aria-expanded={open} onclick={() => (open = !open)}>
    <span class="text">{summary}</span><span class="chev" aria-hidden="true">{open ? '▴' : '▾'}</span>
  </button>

  {#if open}
    <div class="panel drop">
      <div class="top">
        <label class="search">
          <span class="visually-hidden">Find sensors</span>
          <input class="control" type="search" placeholder="Find name, MAC or location" bind:value={query} />
        </label>
        <button class="btn" onclick={() => (selected = [])} disabled={selected.length === 0}>Clear</button>
        <button class="btn" onclick={() => (open = false)}>Done</button>
      </div>
      <p class="hint">
        {selected.length === 0 ? 'Nothing ticked: every sensor is included.' : `${selected.length} of ${sensors.length} sensors ticked.`}
        Graphs compare up to 8 sensors.
      </p>
      <div class="groups">
        {#each groups as [loc, list] (loc)}
          {@const n = list.filter((s) => chosen.has(s.id)).length}
          <fieldset>
            <legend>
              <label class="loc">
                <input type="checkbox" checked={n === list.length} use:indeterminate={n > 0 && n < list.length}
                       onchange={() => toggleGroup(list)} />
                {loc} <span class="n">{list.length}</span>
              </label>
            </legend>
            <div class="list">
              {#each list as s (s.id)}
                <label class="item" title={s.mac}>
                  <input type="checkbox" checked={chosen.has(s.id)} onchange={() => toggle(s.id)} />
                  <span class="name">{s.display_name}</span>
                  {#if !s.last_recorded}<span class="none">no saved data</span>{/if}
                </label>
              {/each}
            </div>
          </fieldset>
        {:else}
          <p class="hint">No sensors match “{query}”.</p>
        {/each}
      </div>
    </div>
  {/if}
</div>

<style>
  .picker { position: relative; min-width: 0; }
  .trigger { display: flex; align-items: center; gap: 8px; width: 100%; cursor: pointer; text-align: left; }
  .text { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .chev { color: var(--ink-2); font-size: 11px; }

  .drop {
    position: absolute; z-index: 20; top: calc(100% + 6px); left: 0;
    width: min(760px, calc(100vw - 40px));
    max-height: min(520px, 70vh); overflow: auto;
    box-shadow: 0 10px 30px rgba(0, 0, 0, .18);
  }
  .top { display: flex; gap: 8px; position: sticky; top: -14px; padding: 0 0 8px; background: var(--surface); }
  .search { flex: 1; min-width: 0; }
  .search input { width: 100%; }
  .hint { margin: 0 0 10px; color: var(--ink-2); font-size: 12.5px; }

  .groups { display: flex; flex-direction: column; gap: 10px; }
  fieldset { border: 0; border-top: 1px solid var(--grid); margin: 0; padding: 6px 0 0; }
  legend { padding: 0; }
  .loc { display: flex; align-items: center; gap: 8px; font-weight: 600; cursor: pointer; }
  .n { color: var(--ink-2); font-weight: 400; font-size: 12px; }
  .list { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 2px 12px; padding: 4px 0 0 4px; }
  .item { display: flex; align-items: center; gap: 8px; min-height: 30px; cursor: pointer; min-width: 0; }
  .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .none { color: var(--ink-2); font-size: 11.5px; white-space: nowrap; }
  input[type="checkbox"] { width: 16px; height: 16px; margin: 0; accent-color: var(--ink); flex: none; }

  @media (max-width: 760px) {
    .drop { position: fixed; left: 12px; right: 12px; top: 64px; width: auto; max-height: calc(100vh - 90px); }
  }
</style>
