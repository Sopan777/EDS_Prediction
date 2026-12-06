/**
 * static/js/rules_settings.js
 * ===========================
 * Prediction rule settings page (templates/rules/settings.html).
 *
 * The page edits a full copy of the effective settings and sends only the
 * differences from the shipped defaults (a sparse override document) to the
 * workspace's API at window.RULES_API_URL, so it can never post across
 * workspaces. API field errors are shown next to the input whose data-field
 * equals the error's field path.
 */
(function () {
  'use strict';

  const API = window.RULES_API_URL;
  const WS = window.RULES_WORKSPACE || 'cri';
  let server = null;   // last GET payload
  let edit = null;     // editable effective settings

  const $ = (id) => document.getElementById(id);

  function esc(v) {
    return String(v === undefined || v === null ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function csrf() {
    if (typeof window.getCSRFToken === 'function') return window.getCSRFToken();
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : '';
  }

  async function call(url, method, body) {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
      body: body === undefined ? undefined : JSON.stringify(body),
      credentials: 'same-origin',
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = { error: 'invalid server response' }; }
    return { ok: res.ok, status: res.status, data };
  }

  function status(msg, kind) {
    const el = $('rules-status');
    if (!el) return;
    el.className = 'text-sm rounded-lg px-4 py-3 ' + (kind === 'error'
      ? 'bg-red-50 text-red-800 border border-red-200'
      : kind === 'ok' ? 'bg-emerald-50 text-emerald-800 border border-emerald-200'
        : 'bg-slate-50 text-slate-700 border border-slate-200');
    el.innerHTML = msg;
  }

  // ---------------------------------------------------------------- render
  function renderActive() {
    const a = server.active || {};
    $('active-meta').innerHTML =
      `Version <b>${esc(a.version)}</b>${a.isDefault ? ' (shipped defaults)' : ''}<br>` +
      `Engine: <b>${esc(a.engine)}</b><br>` +
      (a.createdAt ? `Saved ${esc(a.createdAt)}<br>` : '') +
      `<span class="text-slate-400">checksum ${esc(String(a.checksum || '').slice(0, 12))}…</span>`;
  }

  function renderEngine() {
    const box = $('engine-options');
    box.innerHTML = (server.engines || []).map((e) => `
      <label class="flex items-start gap-2 border border-slate-200 rounded-lg p-3 cursor-pointer hover:bg-slate-50">
        <input type="radio" name="engine" value="${esc(e.id)}" data-field="engine" ${edit.engine === e.id ? 'checked' : ''}>
        <span><span class="font-semibold text-slate-800">${esc(e.id)}</span>${e.id === server.shippedEngine ? ' <span class="text-[10px] text-slate-500">(shipped default)</span>' : ''}<br>
        <span class="text-xs text-slate-500">${esc(e.label)}</span></span>
      </label>`).join('');
    box.querySelectorAll('input[name="engine"]').forEach((r) => r.addEventListener('change', () => { edit.engine = r.value; renderDiff(); }));
  }

  function numberField(label, field, value, step, min, max) {
    return `<label class="block text-xs"><span class="font-semibold text-slate-700">${esc(label)}</span>
      <input type="number" step="${step}" min="${min}" max="${max}" value="${esc(value)}" data-field="${esc(field)}"
        class="rules-num mt-1 w-full border border-slate-300 rounded-lg px-3 py-1.5 text-sm"></label>`;
  }

  function renderThresholds() {
    const parts = [];
    if (WS === 'crin') {
      parts.push(numberField('Location prior weight (0-2)', 'location_prior_weight', edit.location_prior_weight, 0.05, 0, 2));
      const a = (edit.abstention || {}).crin || {};
      parts.push(numberField('Identified: min probability', 'abstention.crin.identified_min_p', a.identified_min_p, 0.01, 0, 1));
      parts.push(numberField('Identified: min margin', 'abstention.crin.identified_min_margin', a.identified_min_margin, 0.01, 0, 1));
      parts.push(numberField('Ambiguous: min probability', 'abstention.crin.ambiguous_min_p', a.ambiguous_min_p, 0.01, 0, 1));
      parts.push(numberField('Out-of-distribution distance (wt%)', 'abstention.crin.ood_l1_pct', a.ood_l1_pct, 0.5, 0.5, 100));
    } else {
      parts.push(numberField('Historic component prior weight (combined engine, 0-1)', 'component_prior_weight', edit.component_prior_weight, 0.05, 0, 1));
      const a = (edit.abstention || {}).cri || {};
      parts.push(numberField('Family: min compatibility', 'abstention.cri.min_compatibility', a.min_compatibility, 0.01, 0, 1));
      parts.push(numberField('Family: min margin', 'abstention.cri.min_margin', a.min_margin, 0.01, 0, 1));
      parts.push(numberField('Family: min evidence', 'abstention.cri.min_evidence', a.min_evidence, 0.05, 0, 1));
      parts.push(numberField('Component: min compatibility', 'abstention.cri.component_min_compatibility', a.component_min_compatibility, 0.01, 0, 1));
      parts.push(numberField('Component: min margin', 'abstention.cri.component_min_margin', a.component_min_margin, 0.01, 0, 1));
    }
    $('threshold-fields').innerHTML = parts.join('');
    $('threshold-fields').querySelectorAll('input.rules-num').forEach((inp) => inp.addEventListener('change', () => {
      setPath(edit, inp.dataset.field, inp.value === '' ? undefined : Number(inp.value));
      renderDiff();
    }));
  }

  function componentRow(fid, cid, tier, idx, len) {
    return `<li class="flex items-center gap-2 py-0.5" data-field="families.${esc(fid)}.${tier}[${idx}]">
      <span class="font-mono text-[11px] ${tier === 'low_prior_components' ? 'text-slate-400' : 'text-slate-800'}">${esc(((edit.components || {})[cid] || {}).display_name || cid)} <span class="text-slate-400">${esc(cid)}</span></span>
      <span class="ml-auto flex gap-1">
        <button type="button" class="comp-act px-1.5 border rounded" data-act="up" data-fid="${esc(fid)}" data-tier="${tier}" data-idx="${idx}" ${idx === 0 ? 'disabled' : ''} title="Move up">&uarr;</button>
        <button type="button" class="comp-act px-1.5 border rounded" data-act="down" data-fid="${esc(fid)}" data-tier="${tier}" data-idx="${idx}" ${idx === len - 1 ? 'disabled' : ''} title="Move down">&darr;</button>
        <button type="button" class="comp-act px-1.5 border rounded" data-act="tier" data-fid="${esc(fid)}" data-tier="${tier}" data-idx="${idx}" title="${tier === 'components' ? 'Move to low-prior tier' : 'Move to supported tier'}">${tier === 'components' ? 'low' : 'sup'}</button>
        <button type="button" class="comp-act px-1.5 border rounded text-red-700" data-act="remove" data-fid="${esc(fid)}" data-tier="${tier}" data-idx="${idx}" title="Remove">&times;</button>
      </span></li>`;
  }

  function renderFamilies() {
    const filter = ($('family-filter').value || '').toLowerCase();
    const ids = server.componentIds || [];
    const rows = Object.entries(edit.families || {}).filter(([fid, f]) =>
      !filter || fid.toLowerCase().includes(filter) || String(f.label || '').toLowerCase().includes(filter));
    $('family-table').innerHTML = rows.map(([fid, f]) => {
      const bands = Object.entries(f.element_bands || {}).map(([el, b]) => `
        <tr data-field="families.${esc(fid)}.element_bands.${esc(el)}">
          <td class="pr-2 font-mono">${esc(el)}</td>
          <td><input type="number" step="0.01" min="0" max="100" value="${esc(b.min)}" class="band-in w-20 border rounded px-1" data-fid="${esc(fid)}" data-el="${esc(el)}" data-k="min" data-field="families.${esc(fid)}.element_bands.${esc(el)}.min"></td>
          <td><input type="number" step="0.01" min="0" max="100" value="${esc(b.max)}" class="band-in w-20 border rounded px-1" data-fid="${esc(fid)}" data-el="${esc(el)}" data-k="max" data-field="families.${esc(fid)}.element_bands.${esc(el)}.max"></td>
          <td class="pl-2"><label><input type="checkbox" class="band-req" data-fid="${esc(fid)}" data-el="${esc(el)}" ${b.required ? 'checked' : ''}> required</label></td>
        </tr>`).join('');
      const sup = f.components || [];
      const low = f.low_prior_components || [];
      const options = ids.filter((c) => !sup.includes(c) && !low.includes(c)).map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join('');
      return `<details class="border border-slate-200 rounded-lg" ${f.enabled ? '' : 'data-disabled="1"'} ${filter && filter === fid.toLowerCase() ? 'open' : ''}>
        <summary class="flex items-center gap-3 px-4 py-2 cursor-pointer">
          <label class="flex items-center gap-2" onclick="event.stopPropagation()">
            <input type="checkbox" class="fam-enabled" data-fid="${esc(fid)}" data-field="families.${esc(fid)}.enabled" ${f.enabled ? 'checked' : ''}>
            <span class="font-mono text-xs font-bold">${esc(fid)}</span>
          </label>
          <span class="text-sm text-slate-700">${esc(f.label)}</span>
          <span class="text-xs text-slate-400">${esc(f.grade_hint)}</span>
          <span class="ml-auto text-xs text-slate-500">${sup.length} supported / ${low.length} low-prior</span>
        </summary>
        <div class="grid gap-4 md:grid-cols-2 px-4 pb-4 pt-2 text-xs" data-field="families.${esc(fid)}">
          <div class="md:col-span-2" data-field="families.${esc(fid)}.label">
            <label class="font-semibold text-slate-700 mb-1 block">Display name <span class="font-normal text-slate-400">(shipped: ${esc(((server.defaults.families || {})[fid] || {}).label)})</span></label>
            <input type="text" maxlength="80" value="${esc(f.label)}" class="fam-label w-full max-w-xl border border-slate-300 rounded px-2 py-1" data-fid="${esc(fid)}" aria-label="Display name of ${esc(fid)}">
          </div>
          <div class="md:col-span-2 text-slate-600" data-field="families.${esc(fid)}.ratios">
            <span class="font-semibold text-slate-700">Ratio gates:</span>
            ${(f.ratios || []).map((r) => `<span class="inline-block font-mono mr-2">${esc(r.num)}/${esc(r.den)} [${esc(r.min)}, ${esc(r.max)}]</span>`).join('') || '<span class="text-slate-400">none</span>'}
            <span class="text-slate-400">(edit them on the Knowledge Base page)</span>
          </div>
          <div><div class="font-semibold text-slate-700 mb-1">Element bands (wt%, metal basis)</div>
            <table class="text-xs">${bands || '<tr><td class="text-slate-400">no bands</td></tr>'}</table></div>
          <div><div class="font-semibold text-slate-700 mb-1">Components (supported tier, in ranking order)</div>
            <ol class="list-decimal pl-5" data-field="families.${esc(fid)}.components">${sup.map((c, i) => componentRow(fid, c, 'components', i, sup.length)).join('') || '<li class="text-slate-400 list-none">none</li>'}</ol>
            <div class="font-semibold text-slate-700 mt-2 mb-1">Low-prior tier (shown last, marked "low prior")</div>
            <ol class="list-decimal pl-5" data-field="families.${esc(fid)}.low_prior_components">${low.map((c, i) => componentRow(fid, c, 'low_prior_components', i, low.length)).join('') || '<li class="text-slate-400 list-none">none</li>'}</ol>
            <div class="flex gap-2 mt-2"><select class="comp-add border rounded px-1" data-fid="${esc(fid)}"><option value="">add component…</option>${options}</select></div>
          </div>
        </div>
      </details>`;
    }).join('');
    wireFamilies();
  }

  function renderComponents() {
    const host = $('component-table');
    if (!host) return;
    const filter = (($('component-filter') || {}).value || '').toLowerCase();
    const defs = (server.defaults.components) || {};
    const rows = Object.entries(edit.components || {}).filter(([cid, c]) =>
      !filter || cid.toLowerCase().includes(filter) || String(c.display_name || '').toLowerCase().includes(filter)
      || String((defs[cid] || {}).display_name || '').toLowerCase().includes(filter));
    host.innerHTML = rows.map(([cid, c]) => {
      const shipped = (defs[cid] || {}).display_name || cid;
      const changed = c.display_name !== shipped;
      return `<label class="block text-xs border ${changed ? 'border-blue-300 bg-blue-50' : 'border-slate-200'} rounded-lg px-3 py-2" data-field="components.${esc(cid)}.display_name">
        <span class="font-mono text-[11px] text-slate-500">${esc(cid)}</span>
        <input type="text" maxlength="80" value="${esc(c.display_name)}" class="comp-name mt-1 w-full border border-slate-300 rounded px-2 py-1" data-cid="${esc(cid)}" aria-label="Display name of ${esc(cid)}">
        ${changed ? `<span class="text-[11px] text-slate-500">Shipped name: ${esc(shipped)}</span>` : ''}
      </label>`;
    }).join('') || '<p class="text-xs text-slate-400">No component matches.</p>';
    host.querySelectorAll('.comp-name').forEach((inp) => {
      inp.addEventListener('input', () => { edit.components[inp.dataset.cid].display_name = inp.value; renderDiff(); });
      inp.addEventListener('change', () => {
        if (!inp.value.trim()) edit.components[inp.dataset.cid].display_name = (defs[inp.dataset.cid] || {}).display_name || inp.dataset.cid;
        renderComponents();
      });
    });
  }

  function wireFamilies() {
    const root = $('family-table');
    root.querySelectorAll('.fam-enabled').forEach((cb) => cb.addEventListener('change', () => {
      edit.families[cb.dataset.fid].enabled = cb.checked; renderDiff();
    }));
    root.querySelectorAll('.fam-label').forEach((inp) => inp.addEventListener('input', () => {
      edit.families[inp.dataset.fid].label = inp.value; renderDiff();
    }));
    root.querySelectorAll('.band-in').forEach((inp) => inp.addEventListener('change', () => {
      const b = edit.families[inp.dataset.fid].element_bands[inp.dataset.el];
      b[inp.dataset.k] = inp.value === '' ? undefined : Number(inp.value); renderDiff();
    }));
    root.querySelectorAll('.band-req').forEach((cb) => cb.addEventListener('change', () => {
      edit.families[cb.dataset.fid].element_bands[cb.dataset.el].required = cb.checked; renderDiff();
    }));
    root.querySelectorAll('.comp-act').forEach((btn) => btn.addEventListener('click', () => {
      const f = edit.families[btn.dataset.fid];
      const tier = btn.dataset.tier;
      const other = tier === 'components' ? 'low_prior_components' : 'components';
      const list = f[tier] = f[tier] || [];
      const i = Number(btn.dataset.idx);
      if (btn.dataset.act === 'up' && i > 0) [list[i - 1], list[i]] = [list[i], list[i - 1]];
      if (btn.dataset.act === 'down' && i < list.length - 1) [list[i + 1], list[i]] = [list[i], list[i + 1]];
      if (btn.dataset.act === 'remove') list.splice(i, 1);
      if (btn.dataset.act === 'tier') { const [c] = list.splice(i, 1); (f[other] = f[other] || []).push(c); }
      renderFamilies(); renderDiff();
    }));
    root.querySelectorAll('.comp-add').forEach((sel) => sel.addEventListener('change', () => {
      if (!sel.value) return;
      (edit.families[sel.dataset.fid].components = edit.families[sel.dataset.fid].components || []).push(sel.value);
      renderFamilies(); renderDiff();
    }));
  }

  // ------------------------------------------------------------ overrides
  function setPath(obj, path, value) {
    const keys = path.split('.');
    let o = obj;
    for (let i = 0; i < keys.length - 1; i += 1) { o[keys[i]] = o[keys[i]] || {}; o = o[keys[i]]; }
    if (value === undefined) delete o[keys[keys.length - 1]]; else o[keys[keys.length - 1]] = value;
  }

  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  function buildOverrides() {
    const d = server.defaults;
    const out = { engine: edit.engine };
    const fams = {};
    Object.entries(edit.families || {}).forEach(([fid, f]) => {
      const df = d.families[fid] || {};
      const o = {};
      if (f.enabled !== df.enabled) o.enabled = f.enabled;
      if (String(f.label || '').trim() !== String(df.label || '') && String(f.label || '').trim()) o.label = String(f.label).trim();
      const bands = {};
      Object.entries(f.element_bands || {}).forEach(([el, b]) => {
        const db = (df.element_bands || {})[el] || {};
        const bo = {};
        if (b.min !== db.min) bo.min = b.min;
        if (b.max !== db.max) bo.max = b.max;
        if (Boolean(b.required) !== Boolean(db.required)) bo.required = Boolean(b.required);
        if (Object.keys(bo).length) {
          // send both bounds so min <= max is checked against the edited pair
          bands[el] = { min: b.min, max: b.max, ...(('required' in bo) ? { required: bo.required } : {}) };
        }
      });
      if (Object.keys(bands).length) o.element_bands = bands;
      // Ratio gates are edited on the Knowledge Base page; keep them when this page saves.
      if (!same(f.ratios || [], df.ratios || [])) o.ratios = f.ratios || [];
      if (!same(f.components || [], df.components || []) || !same(f.low_prior_components || [], df.low_prior_components || [])) {
        o.components = f.components || [];
        o.low_prior_components = f.low_prior_components || [];
      }
      if (Object.keys(o).length) fams[fid] = o;
    });
    if (Object.keys(fams).length) out.families = fams;
    const comps = {};
    Object.entries(edit.components || {}).forEach(([cid, c]) => {
      const shipped = ((d.components || {})[cid] || {}).display_name;
      const name = String(c.display_name || '').trim();
      if (name && name !== shipped) comps[cid] = { display_name: name };
    });
    if (Object.keys(comps).length) out.components = comps;
    ['location_prior_weight', 'component_prior_weight'].forEach((k) => {
      if (edit[k] !== undefined && edit[k] !== d[k]) out[k] = edit[k];
    });
    const abst = {};
    Object.entries(edit.abstention || {}).forEach(([ws, block]) => {
      const db = (d.abstention || {})[ws] || {};
      const bo = {};
      Object.entries(block || {}).forEach(([k, v]) => { if (v !== db[k]) bo[k] = v; });
      if (Object.keys(bo).length) abst[ws] = bo;
    });
    if (Object.keys(abst).length) out.abstention = abst;
    return out;
  }

  function renderDiff() {
    const o = buildOverrides();
    const lines = [];
    if (o.engine !== server.shippedEngine) lines.push(`engine: ${server.shippedEngine} → ${o.engine}`);
    Object.entries(o.families || {}).forEach(([fid, f]) => {
      if ('enabled' in f) lines.push(`${fid}: ${f.enabled ? 'enabled' : 'DISABLED'}`);
      if ('label' in f) lines.push(`${fid}: name → ${f.label}`);
      if ('ratios' in f) lines.push(`${fid} ratio gates: ${f.ratios.map((r) => `${r.num}/${r.den} [${r.min}, ${r.max}]`).join(', ') || 'none'}`);
      Object.entries(f.element_bands || {}).forEach(([el, b]) => lines.push(`${fid}.${el}: [${b.min}, ${b.max}]${'required' in b ? (b.required ? ' required' : ' optional') : ''}`));
      if (f.components) lines.push(`${fid} components: ${f.components.join(', ') || '-'}${f.low_prior_components.length ? ' | low prior: ' + f.low_prior_components.join(', ') : ''}`);
    });
    Object.entries(o.components || {}).forEach(([cid, c]) => lines.push(`${cid}: name → ${c.display_name}`));
    ['location_prior_weight', 'component_prior_weight'].forEach((k) => { if (k in o) lines.push(`${k}: ${server.defaults[k]} → ${o[k]}`); });
    Object.entries(o.abstention || {}).forEach(([ws, b]) => Object.entries(b).forEach(([k, v]) => lines.push(`abstention.${ws}.${k}: ${((server.defaults.abstention || {})[ws] || {})[k]} → ${v}`)));
    $('diff-view').innerHTML = lines.length ? lines.map((l) => `<div>${esc(l)}</div>`).join('') : '<div class="text-slate-400">No differences from the shipped defaults.</div>';
  }

  // --------------------------------------------------------------- errors
  function clearErrors() {
    document.querySelectorAll('.rules-field-error').forEach((e) => e.remove());
    document.querySelectorAll('[data-has-error]').forEach((e) => { e.removeAttribute('data-has-error'); e.classList.remove('ring-2', 'ring-red-400'); });
    document.querySelectorAll('[data-error-for]').forEach((e) => { e.textContent = ''; });
  }

  function showErrors(errors) {
    clearErrors();
    const unplaced = [];
    (errors || []).forEach((err) => {
      let path = err.field || '';
      let target = null;
      while (path && !target) {
        target = document.querySelector(`[data-field="${CSS && CSS.escape ? CSS.escape(path) : path}"]`);
        if (!target) path = path.replace(/(\[\d+\]|\.[^.]*)$/, '');
      }
      const slot = document.querySelector(`[data-error-for="${err.field}"]`);
      if (slot) { slot.textContent = err.message; return; }
      if (!target) { unplaced.push(err); return; }
      target.setAttribute('data-has-error', '1');
      target.classList.add('ring-2', 'ring-red-400');
      const p = document.createElement('p');
      p.className = 'rules-field-error text-xs text-red-600';
      p.textContent = `${err.message} (${err.code})`;
      target.insertAdjacentElement('afterend', p);
    });
    const list = (errors || []).map((e) => `<li><span class="font-mono">${esc(e.field || '(document)')}</span>: ${esc(e.message)} <span class="text-red-400">[${esc(e.code)}]</span></li>`).join('');
    status(`<b>${errors.length} invalid setting(s).</b><ul class="list-disc pl-5 mt-1">${list}</ul>`, 'error');
    return unplaced;
  }

  // -------------------------------------------------------------- actions
  async function validate() {
    const r = await call(`${API}/validate`, 'POST', buildOverrides());
    if (r.ok && r.data.valid) { clearErrors(); status('All settings are valid.', 'ok'); return true; }
    showErrors(r.data.errors || [{ field: '', code: 'error', message: r.data.error || 'validation failed' }]);
    return false;
  }

  async function save() {
    const body = buildOverrides();
    const name = ($('ruleset-name').value || '').trim();
    const r = await call(API, 'POST', { overrides: body, name });
    if (r.status === 201) {
      status(`Saved as version <b>${esc(r.data.version)}</b>. New predictions use it.`, 'ok');
      await load();
    } else {
      showErrors(r.data.errors || [{ field: '', code: 'error', message: r.data.error || `save failed (${r.status})` }]);
    }
  }

  async function reset() {
    if (!window.confirm('Create a new version with the shipped defaults?')) return;
    const r = await call(`${API}/reset`, 'POST', {});
    if (r.status === 201) { status(`Reset: version <b>${esc(r.data.version)}</b> uses the shipped defaults.`, 'ok'); await load(); }
    else status(esc(r.data.error || `reset failed (${r.status})`), 'error');
  }

  async function activate(v) {
    const r = await call(`${API}/versions/${encodeURIComponent(v)}/activate`, 'POST', {});
    if (r.ok) { status(`Version <b>${esc(v)}</b> is active.`, 'ok'); await load(); }
    else status(esc(r.data.error || `activate failed (${r.status})`), 'error');
  }

  async function loadVersions() {
    const r = await call(`${API}/versions`, 'GET');
    const rows = (r.data.versions || []);
    $('version-list').innerHTML = rows.length ? rows.map((v) => `
      <div class="flex items-center gap-3 border border-slate-200 rounded-lg px-3 py-2">
        <span class="font-bold">v${esc(v.version)}</span>
        <span class="text-slate-600">${esc(v.name || (v.isReset ? 'Reset to defaults' : ''))}</span>
        <span class="text-slate-400">${esc(v.engine)} · ${esc(v.createdAt)}</span>
        ${v.isActive ? '<span class="ml-auto text-emerald-700 font-semibold">active</span>'
          : `<button type="button" class="ml-auto px-2 py-1 border rounded btn-activate" data-version="${esc(v.version)}">Activate</button>`}
      </div>`).join('') : '<div class="text-slate-400">No saved versions yet; the shipped defaults (version 0) are in use.</div>';
    $('version-list').querySelectorAll('.btn-activate').forEach((b) => b.addEventListener('click', () => activate(b.dataset.version)));
  }

  async function load() {
    const r = await call(API, 'GET');
    if (!r.ok) { status(esc(r.data.error || `could not load settings (${r.status})`), 'error'); return; }
    server = r.data;
    edit = JSON.parse(JSON.stringify(server.effective));
    renderActive(); renderEngine(); renderThresholds(); renderFamilies(); renderComponents(); renderDiff();
    await loadVersions();
  }

  function init() {
    if (!API || !document.getElementById('rules-settings-root')) return;
    $('btn-validate').addEventListener('click', validate);
    $('btn-save').addEventListener('click', save);
    $('btn-reset').addEventListener('click', reset);
    $('family-filter').addEventListener('input', renderFamilies);
    if ($('component-filter')) $('component-filter').addEventListener('input', renderComponents);
    // Opened from the Knowledge Base: show only the requested family.
    const wanted = new URLSearchParams(window.location.search).get('family');
    if (wanted) {
      $('family-filter').value = wanted;
      load().then(() => { const el = $('family-table'); if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'start' }); });
      return;
    }
    load();
  }

  if (typeof module !== 'undefined' && module.exports) {
    module.exports = { esc };
  } else if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
