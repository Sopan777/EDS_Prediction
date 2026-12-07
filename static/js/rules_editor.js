/**
 * static/js/rules_editor.js
 * =========================
 * Prediction Rules tab of the Knowledge Base (templates/partials/kb_rules.html), the same on CRI and CRIN.
 *
 * The page edits a copy of the effective settings and sends only the differences from the shipped defaults
 * (a sparse override document) to window.RULES_API_URL, the rules API of its own workspace. One editor covers
 * the engine, the thresholds, every material family (on/off, name, element bands, ratio gates, components) and
 * the component names, so there is a single place where rules change. Saving, resetting and activating a version
 * reload the page so every tab shows the rules the engine now uses.
 *
 * Buttons anywhere on the page with data-edit-rules="<family id>" (and optionally data-section="bands|ratios|
 * components|name") open this tab on that family. Pure helpers are exported under Node for
 * tests/js/rules_editor.test.mjs.
 */
(function (root) {
  'use strict';

  const SYMBOLS = ('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr '
    + 'Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl '
    + 'Pb Bi Po At Rn Fr Ra Ac Th Pa U').split(' ');

  function esc(v) {
    return String(v === undefined || v === null ? '' : v)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /** JSON with sorted keys, so two documents with the same content compare equal. */
  function stable(v) {
    if (Array.isArray(v)) return `[${v.map(stable).join(',')}]`;
    if (v && typeof v === 'object') return `{${Object.keys(v).sort().map((k) => `${JSON.stringify(k)}:${stable(v[k])}`).join(',')}}`;
    return JSON.stringify(v === undefined ? null : v);
  }
  const same = (a, b) => stable(a) === stable(b);

  const numOrRaw = (v) => (v === '' || v === null || v === undefined ? v : (Number.isFinite(Number(v)) ? Number(v) : v));

  /** A ratio gate as sent to the API: {num, den, min, max, note} with trimmed text. */
  function ratioRow(r) {
    const x = r || {};
    return { num: String(x.num || '').trim(), den: String(x.den || '').trim(), min: numOrRaw(x.min), max: numOrRaw(x.max), note: String(x.note || '').trim() };
  }

  /** Sparse overrides: only what differs from the shipped defaults `d`. `edit` is the full editable copy. */
  function buildOverrides(edit, d) {
    const out = { engine: edit.engine };
    const fams = {};
    Object.entries(edit.families || {}).forEach(([fid, f]) => {
      const df = (d.families || {})[fid] || {};
      const o = {};
      if (f.enabled !== df.enabled) o.enabled = f.enabled;
      const label = String(f.label || '').trim();
      if (label && label !== String(df.label || '')) o.label = label;
      const bands = {};
      Object.entries(f.element_bands || {}).forEach(([el, b]) => {
        const db = (df.element_bands || {})[el] || {};
        const changed = b.min !== db.min || b.max !== db.max || Boolean(b.required) !== Boolean(db.required);
        if (changed) {
          // both bounds are sent so min <= max is checked against the edited pair
          bands[el] = { min: b.min, max: b.max };
          if (Boolean(b.required) !== Boolean(db.required)) bands[el].required = Boolean(b.required);
        }
      });
      if (Object.keys(bands).length) o.element_bands = bands;
      const ratios = (f.ratios || []).map(ratioRow);
      if (!same(ratios, (df.ratios || []).map(ratioRow))) o.ratios = ratios;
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

  /** Flat path -> value map of a document, used to count changes. */
  function flatten(v, prefix, out) {
    const o = out || {};
    if (v && typeof v === 'object' && !Array.isArray(v)) {
      Object.keys(v).forEach((k) => flatten(v[k], prefix ? `${prefix}.${k}` : k, o));
    } else {
      o[prefix] = stable(v);
    }
    return o;
  }

  /** Number of settings that differ between two override documents (the unsaved changes). */
  function changeCount(current, saved) {
    const a = flatten(current || {}, '');
    const b = flatten(saved || {}, '');
    const keys = new Set([...Object.keys(a), ...Object.keys(b)]);
    let n = 0;
    keys.forEach((k) => { if (a[k] !== b[k]) n += 1; });
    return n;
  }

  /** Human readable list of the overrides (the "changes from the shipped defaults" panel). */
  function diffLines(o, d, shippedEngine) {
    const lines = [];
    if (o.engine && o.engine !== shippedEngine) lines.push(`Engine: ${shippedEngine} -> ${o.engine}`);
    Object.entries(o.families || {}).forEach(([fid, f]) => {
      if ('enabled' in f) lines.push(`${fid}: ${f.enabled ? 'switched on' : 'switched off'}`);
      if ('label' in f) lines.push(`${fid}: name -> ${f.label}`);
      Object.entries(f.element_bands || {}).forEach(([el, b]) => lines.push(`${fid} ${el}: [${b.min}, ${b.max}]${'required' in b ? (b.required ? ' required' : ' optional') : ''}`));
      if ('ratios' in f) lines.push(`${fid} ratio gates: ${f.ratios.map((r) => `${r.num}/${r.den} [${r.min}, ${r.max}]`).join(', ') || 'none'}`);
      if (f.components) lines.push(`${fid} components: ${f.components.join(', ') || '-'}${(f.low_prior_components || []).length ? ` | low prior: ${f.low_prior_components.join(', ')}` : ''}`);
    });
    Object.entries(o.components || {}).forEach(([cid, c]) => lines.push(`${cid}: name -> ${c.display_name}`));
    ['location_prior_weight', 'component_prior_weight'].forEach((k) => { if (k in o) lines.push(`${k}: ${d[k]} -> ${o[k]}`); });
    Object.entries(o.abstention || {}).forEach(([ws, b]) => Object.entries(b).forEach(([k, v]) => lines.push(`${k}: ${((d.abstention || {})[ws] || {})[k]} -> ${v}`)));
    return lines;
  }

  const api = { SYMBOLS, esc, stable, ratioRow, buildOverrides, changeCount, diffLines };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.RulesEditorCore = api;
  if (typeof document === 'undefined') return;

  // ================================================================== browser
  const $ = (id) => document.getElementById(id);
  const API = root.RULES_API_URL;
  const WS = root.RULES_WORKSPACE || 'cri';
  let server = null;
  let edit = null;
  let saved = {};
  let pendingFocus = null;
  const openFams = new Set();
  const clone = (v) => JSON.parse(JSON.stringify(v));

  function csrf() {
    if (typeof root.getCSRFToken === 'function') return root.getCSRFToken();
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  async function call(url, method, body) {
    const res = await fetch(url, {
      method, credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = { error: 'The server sent an unexpected answer.' }; }
    return { ok: res.ok, status: res.status, data };
  }

  function status(html, kind) {
    const el = $('rules-status');
    if (!el) return;
    el.className = `ui-note${kind ? ` ${kind}` : ''}`;
    el.innerHTML = html;
    el.classList.toggle('hidden', !html);
  }

  /** Reload the page on the rules tab (after save / reset / activate), keeping the selected family. */
  function reloadOnRules(extra) {
    const u = new URL(location.href);
    u.searchParams.set('tab', 'rules');
    Object.entries(extra || {}).forEach(([k, v]) => u.searchParams.set(k, v));
    root.__rulesLeaving = true;
    location.href = u.toString();
  }

  // ------------------------------------------------------------ render: top
  function renderActive() {
    const a = server.active || {};
    $('active-meta').innerHTML = `<div class="ui-stat-value" style="font-size:18px">Version ${esc(a.version)}</div>
      <div class="ui-muted-sm">${a.isDefault ? 'Shipped defaults' : esc(a.name || 'Saved rule set')} &middot; engine <b>${esc(a.engine)}</b></div>
      ${a.createdAt ? `<div class="ui-muted-sm">Saved ${esc(a.createdAt)}</div>` : ''}`;
  }

  function renderEngine() {
    $('engine-options').innerHTML = (server.engines || []).map((e) => `
      <label class="ui-choice${edit.engine === e.id ? ' on' : ''}">
        <input type="radio" name="engine" value="${esc(e.id)}" data-field="engine" ${edit.engine === e.id ? 'checked' : ''}>
        <span class="min-w-0"><span class="font-bold text-slate-900">${esc(e.id)}</span>
          ${e.id === server.shippedEngine ? '<span class="ui-badge" style="margin-left:4px">shipped default</span>' : ''}
          <span class="block ui-muted-sm mt-1">${esc(e.label)}</span></span>
      </label>`).join('');
  }

  function numberField(label, field, value, step, min, max) {
    return `<label class="block"><span class="ui-label">${esc(label)}</span>
      <input type="number" step="${step}" min="${min}" max="${max}" value="${esc(value)}" data-field="${esc(field)}" data-num="${esc(field)}" class="ui-input"></label>`;
  }

  function renderThresholds() {
    const parts = [];
    if (WS === 'crin') {
      const a = (edit.abstention || {}).crin || {};
      parts.push(numberField('Location prior weight (0-2)', 'location_prior_weight', edit.location_prior_weight, 0.05, 0, 2));
      parts.push(numberField('Identified: min probability', 'abstention.crin.identified_min_p', a.identified_min_p, 0.01, 0, 1));
      parts.push(numberField('Identified: min margin', 'abstention.crin.identified_min_margin', a.identified_min_margin, 0.01, 0, 1));
      parts.push(numberField('Ambiguous: min probability', 'abstention.crin.ambiguous_min_p', a.ambiguous_min_p, 0.01, 0, 1));
      parts.push(numberField('Out-of-distribution distance (wt%)', 'abstention.crin.ood_l1_pct', a.ood_l1_pct, 0.5, 0.5, 100));
    } else {
      const a = (edit.abstention || {}).cri || {};
      parts.push(numberField('Historic component prior weight (combined engine, 0-1)', 'component_prior_weight', edit.component_prior_weight, 0.05, 0, 1));
      parts.push(numberField('Family: min compatibility', 'abstention.cri.min_compatibility', a.min_compatibility, 0.01, 0, 1));
      parts.push(numberField('Family: min margin', 'abstention.cri.min_margin', a.min_margin, 0.01, 0, 1));
      parts.push(numberField('Family: min evidence', 'abstention.cri.min_evidence', a.min_evidence, 0.05, 0, 1));
      parts.push(numberField('Component: min compatibility', 'abstention.cri.component_min_compatibility', a.component_min_compatibility, 0.01, 0, 1));
      parts.push(numberField('Component: min margin', 'abstention.cri.component_min_margin', a.component_min_margin, 0.01, 0, 1));
    }
    $('threshold-fields').innerHTML = parts.join('');
  }

  // ------------------------------------------------------- render: families
  const compName = (cid) => ((edit.components || {})[cid] || {}).display_name || cid;

  function familyChanged(fid) {
    const o = buildOverrides(edit, server.defaults);
    return Boolean((o.families || {})[fid]);
  }

  function bandsHtml(fid, f) {
    const rows = Object.entries(f.element_bands || {}).map(([el, b]) => `
      <tr data-field="families.${esc(fid)}.element_bands.${esc(el)}">
        <td class="strong ui-mono">${esc(el)}</td>
        <td><input type="number" step="0.01" min="0" max="100" class="ui-input sm mono" style="width:92px" value="${esc(b.min)}" data-band="${esc(fid)}|${esc(el)}|min" data-field="families.${esc(fid)}.element_bands.${esc(el)}.min" aria-label="${esc(el)} minimum"></td>
        <td><input type="number" step="0.01" min="0" max="100" class="ui-input sm mono" style="width:92px" value="${esc(b.max)}" data-band="${esc(fid)}|${esc(el)}|max" data-field="families.${esc(fid)}.element_bands.${esc(el)}.max" aria-label="${esc(el)} maximum"></td>
        <td><label class="ui-switch"><input type="checkbox" data-band="${esc(fid)}|${esc(el)}|required" ${b.required ? 'checked' : ''}><span class="track"></span><span>${b.required ? 'Required' : 'Optional'}</span></label></td>
      </tr>`).join('');
    return `<div data-sec="bands">
      <div class="ui-h3 mb-2">Element bands <span class="ui-muted-sm" style="text-transform:none;letter-spacing:0">(wt%, metal basis)</span></div>
      <div class="ui-table-wrap"><table class="ui-table"><thead><tr><th>Element</th><th>Min</th><th>Max</th><th>Role</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="4" class="none">No element bands.</td></tr>'}</tbody></table></div></div>`;
  }

  function ratiosHtml(fid, f) {
    const shipped = (((server.defaults.families || {})[fid] || {}).ratios || []);
    const rows = (f.ratios || []).map((r, i) => `
      <tr data-field="families.${esc(fid)}.ratios[${i}]">
        <td style="white-space:nowrap">
          <input class="ui-input sm mono" style="width:58px;display:inline-block" list="rx-elements" value="${esc(r.num)}" data-ratio="${esc(fid)}|${i}|num" data-field="families.${esc(fid)}.ratios[${i}].num" aria-label="Numerator element">
          <span class="ui-muted" style="margin:0 2px">/</span>
          <input class="ui-input sm mono" style="width:58px;display:inline-block" list="rx-elements" value="${esc(r.den)}" data-ratio="${esc(fid)}|${i}|den" data-field="families.${esc(fid)}.ratios[${i}].den" aria-label="Denominator element"></td>
        <td><input type="number" step="0.01" min="0" max="1000" class="ui-input sm mono" style="width:84px" value="${esc(r.min)}" data-ratio="${esc(fid)}|${i}|min" data-field="families.${esc(fid)}.ratios[${i}].min" aria-label="Minimum ratio"></td>
        <td><input type="number" step="0.01" min="0" max="1000" class="ui-input sm mono" style="width:84px" value="${esc(r.max)}" data-ratio="${esc(fid)}|${i}|max" data-field="families.${esc(fid)}.ratios[${i}].max" aria-label="Maximum ratio"></td>
        <td style="width:100%"><input class="ui-input sm" maxlength="300" value="${esc(r.note)}" placeholder="Why this band (optional)" data-ratio="${esc(fid)}|${i}|note" data-field="families.${esc(fid)}.ratios[${i}].note" aria-label="Rationale"></td>
        <td class="r"><button type="button" class="ui-icon-btn danger" data-act="ratio-remove" data-fid="${esc(fid)}" data-i="${i}" title="Remove this gate" aria-label="Remove gate ${i + 1}">&times;</button></td>
      </tr>`).join('');
    const changed = !same((f.ratios || []).map(ratioRow), shipped.map(ratioRow));
    return `<div data-sec="ratios" data-field="families.${esc(fid)}.ratios">
      <div class="flex flex-wrap items-center justify-between gap-2 mb-2">
        <div class="ui-h3">Ratio gates <span class="ui-muted-sm" style="text-transform:none;letter-spacing:0">(a measured ratio outside [min, max] contradicts the family)</span></div>
        <div class="flex gap-2">
          ${changed ? `<button type="button" class="ui-btn sm" data-act="ratio-restore" data-fid="${esc(fid)}">Restore shipped gates</button>` : ''}
          <button type="button" class="ui-btn sm" data-act="ratio-add" data-fid="${esc(fid)}" ${(f.ratios || []).length >= 12 ? 'disabled' : ''}>+ Add ratio gate</button>
        </div>
      </div>
      <div class="ui-table-wrap"><table class="ui-table"><thead><tr><th>Numerator / Denominator</th><th>Min</th><th>Max</th><th>Rationale</th><th></th></tr></thead>
      <tbody>${rows || '<tr><td colspan="5" class="none">No ratio gates. The family is judged by its element bands only.</td></tr>'}</tbody></table></div></div>`;
  }

  function compList(fid, tier, list) {
    return list.map((cid, i) => `
      <li class="flex items-center gap-2 py-1.5 border-b border-slate-100 last:border-none" data-field="families.${esc(fid)}.${tier}[${i}]">
        <span class="ui-mono ui-muted-sm" style="width:22px">${i + 1}</span>
        <span class="min-w-0 flex-1"><span class="font-semibold text-slate-900 text-xs">${esc(compName(cid))}</span> <span class="ui-muted-sm ui-mono">${esc(cid)}</span></span>
        <button type="button" class="ui-icon-btn" data-act="comp-up" data-fid="${esc(fid)}" data-tier="${tier}" data-i="${i}" ${i === 0 ? 'disabled' : ''} title="Move up" aria-label="Move up">&uarr;</button>
        <button type="button" class="ui-icon-btn" data-act="comp-down" data-fid="${esc(fid)}" data-tier="${tier}" data-i="${i}" ${i === list.length - 1 ? 'disabled' : ''} title="Move down" aria-label="Move down">&darr;</button>
        <button type="button" class="ui-btn sm" data-act="comp-tier" data-fid="${esc(fid)}" data-tier="${tier}" data-i="${i}">${tier === 'components' ? 'Low prior' : 'Supported'}</button>
        <button type="button" class="ui-icon-btn danger" data-act="comp-remove" data-fid="${esc(fid)}" data-tier="${tier}" data-i="${i}" title="Remove" aria-label="Remove ${esc(compName(cid))}">&times;</button>
      </li>`).join('');
  }

  function componentsHtml(fid, f) {
    const sup = f.components || [];
    const low = f.low_prior_components || [];
    const options = (server.componentIds || []).filter((c) => !sup.includes(c) && !low.includes(c))
      .map((c) => `<option value="${esc(c)}">${esc(compName(c))} (${esc(c)})</option>`).join('');
    return `<div data-sec="components">
      <div class="ui-h3 mb-2">Components <span class="ui-muted-sm" style="text-transform:none;letter-spacing:0">(ranking order)</span></div>
      <div class="grid gap-3 md:grid-cols-2">
        <div><div class="ui-label">Supported</div><ol class="ui-table-wrap px-3" data-field="families.${esc(fid)}.components">${compList(fid, 'components', sup) || '<li class="ui-muted-sm py-2">None</li>'}</ol></div>
        <div><div class="ui-label">Low prior (shown last, marked "low prior")</div><ol class="ui-table-wrap px-3" data-field="families.${esc(fid)}.low_prior_components">${compList(fid, 'low_prior_components', low) || '<li class="ui-muted-sm py-2">None</li>'}</ol></div>
      </div>
      <select class="ui-input sm mt-2" style="max-width:360px" data-act="comp-add" data-fid="${esc(fid)}" aria-label="Add a component"><option value="">+ Add a component&hellip;</option>${options}</select>
    </div>`;
  }

  function familyHtml(fid, f) {
    const df = (server.defaults.families || {})[fid] || {};
    const open = openFams.has(fid);
    const nb = Object.keys(f.element_bands || {}).length;
    const nr = (f.ratios || []).length;
    const nc = (f.components || []).length + (f.low_prior_components || []).length;
    return `<details class="ui-panel" style="padding:0" data-fam="${esc(fid)}" ${open ? 'open' : ''}>
      <summary class="flex flex-wrap items-center gap-3 px-4 py-3 cursor-pointer">
        <label class="ui-switch" title="${f.enabled ? 'Switch this family off' : 'Switch this family on'}">
          <input type="checkbox" data-enabled="${esc(fid)}" data-field="families.${esc(fid)}.enabled" ${f.enabled ? 'checked' : ''} aria-label="${esc(fid)} enabled"><span class="track"></span></label>
        <span class="ui-code">${esc(fid)}</span>
        <span class="font-bold text-slate-900 text-sm">${esc(f.label)}</span>
        <span class="ui-muted-sm">${esc(f.grade_hint)}</span>
        <span data-fam-badges="${esc(fid)}">${familyBadges(fid, f)}</span>
        <span class="ml-auto ui-muted-sm">${nb} bands &middot; ${nr} gate${nr === 1 ? '' : 's'} &middot; ${nc} components</span>
      </summary>
      ${open ? `<div class="px-4 pb-4 pt-2 grid gap-5 border-t border-slate-100" data-field="families.${esc(fid)}">
        <div data-sec="name" class="max-w-xl" data-field="families.${esc(fid)}.label">
          <label class="ui-label">Display name <span class="ui-muted-sm" style="font-weight:500">(shipped: ${esc(df.label)})</span></label>
          <input type="text" maxlength="80" class="ui-input" value="${esc(f.label)}" data-label="${esc(fid)}" aria-label="Display name of ${esc(fid)}">
        </div>
        <div style="max-width:760px">${bandsHtml(fid, f)}</div>
        ${ratiosHtml(fid, f)}
        ${componentsHtml(fid, f)}
      </div>` : ''}
    </details>`;
  }

  function familyBadges(fid, f) {
    const out = [];
    if (!f.enabled) out.push('<span class="ui-badge">Off</span>');
    if (familyChanged(fid)) out.push('<span class="ui-badge blue">Changed</span>');
    return out.join(' ');
  }

  function renderFamilies() {
    const q = ($('family-filter').value || '').trim().toLowerCase();
    const rows = Object.entries(edit.families || {}).filter(([fid, f]) =>
      !q || fid.toLowerCase().includes(q) || String(f.label || '').toLowerCase().includes(q) || String(f.grade_hint || '').toLowerCase().includes(q));
    $('family-table').innerHTML = rows.map(([fid, f]) => familyHtml(fid, f)).join('')
      || `<p class="ui-muted">No family matches "${esc(q)}".</p>`;
    if (!$('rx-elements')) {
      const dl = document.createElement('datalist');
      dl.id = 'rx-elements';
      dl.innerHTML = SYMBOLS.map((s) => `<option value="${s}"></option>`).join('');
      document.body.appendChild(dl);
    }
  }

  function renderComponents() {
    const host = $('component-table');
    const q = ($('component-filter').value || '').trim().toLowerCase();
    const defs = server.defaults.components || {};
    const rows = Object.entries(edit.components || {}).filter(([cid, c]) => !q || cid.toLowerCase().includes(q)
      || String(c.display_name || '').toLowerCase().includes(q) || String((defs[cid] || {}).display_name || '').toLowerCase().includes(q));
    host.innerHTML = rows.map(([cid, c]) => {
      const shipped = (defs[cid] || {}).display_name || cid;
      const changed = String(c.display_name || '').trim() && c.display_name !== shipped;
      return `<label class="ui-stat block" style="padding:10px 12px${changed ? ';border-color:#93C5FD' : ''}" data-field="components.${esc(cid)}.display_name">
        <span class="ui-mono ui-muted-sm">${esc(cid)}</span>
        <input type="text" maxlength="80" class="ui-input sm mt-1" value="${esc(c.display_name)}" data-comp-name="${esc(cid)}" aria-label="Display name of ${esc(cid)}">
        ${changed ? `<span class="ui-muted-sm">Shipped name: ${esc(shipped)}</span>` : ''}
      </label>`;
    }).join('') || '<p class="ui-muted">No component matches.</p>';
  }

  // ---------------------------------------------------------- live summary
  function currentOverrides() { return buildOverrides(edit, server.defaults); }

  function refreshSummary() {
    const o = currentOverrides();
    const lines = diffLines(o, server.defaults, server.shippedEngine);
    $('diff-view').innerHTML = lines.length ? lines.map((l) => `<div>${esc(l)}</div>`).join('') : '<div class="ui-muted">No differences from the shipped defaults.</div>';
    const n = changeCount(o, saved);
    const badge = $('rules-dirty');
    badge.textContent = n ? `${n} unsaved change${n === 1 ? '' : 's'}` : 'No unsaved changes';
    badge.className = `ui-badge${n ? ' amber' : ''}`;
    $('btn-discard').disabled = !n;
    document.querySelectorAll('[data-fam-badges]').forEach((el) => {
      const fid = el.dataset.famBadges;
      el.innerHTML = familyBadges(fid, edit.families[fid]);
    });
    document.querySelectorAll('#engine-options .ui-choice').forEach((c) => {
      c.classList.toggle('on', c.querySelector('input').checked);
    });
  }

  const isDirty = () => Boolean(server) && changeCount(currentOverrides(), saved) > 0;

  // ---------------------------------------------------------------- events
  function setPath(obj, path, value) {
    const keys = path.split('.');
    let o = obj;
    for (let i = 0; i < keys.length - 1; i += 1) { o[keys[i]] = o[keys[i]] || {}; o = o[keys[i]]; }
    if (value === undefined) delete o[keys[keys.length - 1]]; else o[keys[keys.length - 1]] = value;
  }

  function onInput(ev) {
    const t = ev.target;
    const d = t.dataset || {};
    if (d.num) { setPath(edit, d.num, t.value === '' ? undefined : Number(t.value)); }
    else if (t.name === 'engine') { edit.engine = t.value; }
    else if (d.enabled) { edit.families[d.enabled].enabled = t.checked; }
    else if (d.label) { edit.families[d.label].label = t.value; }
    else if (d.band) {
      const [fid, el, k] = d.band.split('|');
      const b = edit.families[fid].element_bands[el];
      if (k === 'required') { b.required = t.checked; const s = t.parentElement.querySelector('span:last-child'); if (s) s.textContent = t.checked ? 'Required' : 'Optional'; }
      else b[k] = t.value === '' ? undefined : Number(t.value);
    } else if (d.ratio) {
      const [fid, i, k] = d.ratio.split('|');
      const r = edit.families[fid].ratios[Number(i)];
      r[k] = (k === 'min' || k === 'max') ? (t.value === '' ? '' : Number(t.value)) : (k === 'note' ? t.value : t.value.trim());
    } else if (d.compName) {
      edit.components[d.compName].display_name = t.value;
      if (ev.type === 'change' && !t.value.trim()) {
        edit.components[d.compName].display_name = ((server.defaults.components || {})[d.compName] || {}).display_name || d.compName;
        renderComponents();
      }
    } else return;
    t.classList.remove('invalid');
    refreshSummary();
  }

  function onClick(ev) {
    // The on/off switch sits in the family header: toggle it without opening or closing the family.
    const sw = ev.target.closest('summary .ui-switch');
    if (sw) {
      const inp = sw.querySelector('input');
      if (ev.target === inp) return; // keyboard (space) on the checkbox itself
      ev.preventDefault();
      inp.checked = !inp.checked;
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      return;
    }
    const b = ev.target.closest('[data-act]');
    if (!b || b.tagName === 'SELECT') return;
    const fid = b.dataset.fid;
    const f = fid && edit.families[fid];
    if (!f) return;
    const i = Number(b.dataset.i);
    const act = b.dataset.act;
    if (act === 'ratio-add') (f.ratios = f.ratios || []).push({ num: '', den: '', min: 0, max: 1, note: '' });
    if (act === 'ratio-remove') f.ratios.splice(i, 1);
    if (act === 'ratio-restore') f.ratios = clone((((server.defaults.families || {})[fid] || {}).ratios || []));
    if (act.startsWith('comp-')) {
      const tier = b.dataset.tier;
      const other = tier === 'components' ? 'low_prior_components' : 'components';
      const list = f[tier] = f[tier] || [];
      if (act === 'comp-up' && i > 0) [list[i - 1], list[i]] = [list[i], list[i - 1]];
      if (act === 'comp-down' && i < list.length - 1) [list[i + 1], list[i]] = [list[i], list[i + 1]];
      if (act === 'comp-remove') list.splice(i, 1);
      if (act === 'comp-tier') { const [c] = list.splice(i, 1); (f[other] = f[other] || []).push(c); }
    }
    renderFamilies();
    refreshSummary();
    if (act === 'ratio-add') {
      const rows = document.querySelectorAll(`[data-fam="${fid}"] [data-ratio$="|num"]`);
      if (rows.length) rows[rows.length - 1].focus();
    }
  }

  function onSelect(ev) {
    const s = ev.target;
    if (s.dataset.act !== 'comp-add' || !s.value) return;
    const f = edit.families[s.dataset.fid];
    (f.components = f.components || []).push(s.value);
    renderFamilies();
    refreshSummary();
  }

  function onToggle(ev) {
    const d = ev.target;
    if (!d.matches || !d.matches('details[data-fam]')) return;
    const fid = d.dataset.fam;
    if (d.open && !openFams.has(fid)) { openFams.add(fid); d.outerHTML = familyHtml(fid, edit.families[fid]); }
    else if (!d.open && openFams.has(fid)) { openFams.delete(fid); d.outerHTML = familyHtml(fid, edit.families[fid]); }
  }

  /** Open the rules tab on one family (from the Families tab, the Ratio Gates tab, or ?tab=rules&rfam=). */
  function focusFamily(fid, section) {
    if (typeof root.switchKbTab === 'function') root.switchKbTab('rules');
    if (!server) { pendingFocus = { fid, section }; return; }
    if (!edit.families[fid]) return;
    $('family-filter').value = '';
    openFams.add(fid);
    renderFamilies();
    const fam = document.querySelector(`[data-fam="${CSS.escape(fid)}"]`);
    const target = (section && fam && fam.querySelector(`[data-sec="${section}"]`)) || fam;
    if (target && target.scrollIntoView) target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    if (fam) { fam.style.boxShadow = '0 0 0 2px #ED0007'; setTimeout(() => { fam.style.boxShadow = ''; }, 1600); }
  }

  // ------------------------------------------------------------------ errors
  function clearErrors() {
    document.querySelectorAll('.rx-err').forEach((e) => e.remove());
    document.querySelectorAll('#rules-settings-root .invalid').forEach((e) => e.classList.remove('invalid'));
    document.querySelectorAll('#rules-settings-root [data-error-for]').forEach((e) => { e.textContent = ''; });
  }

  function showErrors(errors) {
    clearErrors();
    (errors || []).forEach((err) => {
      const famMatch = /^families\.([^.[]+)/.exec(err.field || '');
      if (famMatch && edit.families[famMatch[1]] && !openFams.has(famMatch[1])) { openFams.add(famMatch[1]); renderFamilies(); }
    });
    (errors || []).forEach((err) => {
      const slot = document.querySelector(`[data-error-for="${CSS.escape(err.field || '')}"]`);
      if (slot) { slot.textContent = err.message; return; }
      let path = err.field || '';
      let target = null;
      while (path && !target) {
        target = document.querySelector(`#rules-settings-root [data-field="${CSS.escape(path)}"]`);
        if (!target) path = path.replace(/(\[\d+\]|\.[^.]*)$/, '');
      }
      if (!target) return;
      if (target.matches('input, select')) target.classList.add('invalid');
      const p = document.createElement('p');
      p.className = 'rx-err text-xs text-red-600 mt-1';
      p.textContent = err.message;
      (target.tagName === 'TR' ? target.lastElementChild : target).appendChild(p);
    });
    const list = (errors || []).map((e) => `<li><span class="ui-mono">${esc(e.field || 'rule set')}</span>: ${esc(e.message)}</li>`).join('');
    status(`<b>${(errors || []).length} setting${(errors || []).length === 1 ? '' : 's'} need fixing. Nothing was saved.</b><ul class="list-disc pl-5 mt-1">${list}</ul>`, 'error');
    const first = document.querySelector('#rules-settings-root .invalid, #rules-settings-root .rx-err');
    if (first && first.scrollIntoView) first.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  // ----------------------------------------------------------------- actions
  async function validate() {
    const r = await call(`${API}/validate`, 'POST', currentOverrides());
    if (r.ok && r.data.valid) { clearErrors(); status('All settings are valid. Nothing was saved yet.', 'ok'); return; }
    showErrors(r.data.errors || [{ field: '', code: 'error', message: r.data.error || `Validation failed (${r.status}).` }]);
  }

  async function save() {
    const name = ($('ruleset-name').value || '').trim();
    $('btn-save').disabled = true;
    const r = await call(API, 'POST', { overrides: currentOverrides(), name });
    $('btn-save').disabled = false;
    if (r.status === 201) { reloadOnRules({ saved: r.data.version }); return; }
    if (r.status === 401 || r.status === 403) { status('Your account is not allowed to change the prediction rules.', 'error'); return; }
    showErrors(r.data.errors || [{ field: '', code: 'error', message: r.data.error || `Save failed (${r.status}).` }]);
  }

  async function reset() {
    if (!root.confirm('Create a new version with the shipped defaults? Every change listed on the left is removed.')) return;
    const r = await call(`${API}/reset`, 'POST', {});
    if (r.status === 201) { reloadOnRules({ saved: r.data.version, reset: 1 }); return; }
    status(esc(r.data.error || `Reset failed (${r.status}).`), 'error');
  }

  async function activate(v) {
    if (isDirty() && !root.confirm('Discard the unsaved changes and activate this version?')) return;
    const r = await call(`${API}/versions/${encodeURIComponent(v)}/activate`, 'POST', {});
    if (r.ok) { reloadOnRules({ activated: v }); return; }
    status(esc(r.data.error || `Activate failed (${r.status}).`), 'error');
  }

  function discard() {
    edit = clone(server.effective);
    clearErrors();
    renderAll();
    status('Unsaved changes discarded.', '');
  }

  async function loadVersions() {
    const r = await call(`${API}/versions`, 'GET');
    const rows = r.data.versions || [];
    $('version-list').innerHTML = rows.length ? rows.map((v) => `
      <div class="flex flex-wrap items-center gap-2 border border-slate-200 rounded-lg px-3 py-2 text-xs">
        <span class="ui-code">v${esc(v.version)}</span>
        <span class="font-semibold text-slate-800">${esc(v.name || (v.isReset ? 'Reset to defaults' : 'Unnamed version'))}</span>
        <span class="ui-muted-sm">${esc(v.engine)} &middot; ${esc(v.createdAt)}${v.createdBy ? ` &middot; ${esc(v.createdBy)}` : ''}</span>
        <span class="flex-1"></span>
        ${v.isActive ? '<span class="ui-badge green">Active</span>'
          : `<button type="button" class="ui-btn sm" data-activate="${esc(v.version)}">Activate</button>`}
      </div>`).join('') : '<div class="ui-muted">No saved versions yet. The shipped defaults (version 0) are in use.</div>';
    $('version-list').querySelectorAll('[data-activate]').forEach((b) => b.addEventListener('click', () => activate(b.dataset.activate)));
  }

  function renderAll() {
    renderActive(); renderEngine(); renderThresholds(); renderFamilies(); renderComponents(); refreshSummary();
  }

  async function load() {
    const r = await call(API, 'GET');
    if (!r.ok) {
      const denied = r.status === 401 || r.status === 403;
      status(denied ? 'Your account can view the Knowledge Base but not the prediction rules.' : esc(r.data.error || `Could not load the rules (${r.status}).`), 'error');
      $('active-meta').textContent = '-';
      document.querySelectorAll('#rules-settings-root .rx-actions button').forEach((b) => { b.disabled = true; });
      return;
    }
    server = r.data;
    saved = clone(server.overrides || {});
    edit = clone(server.effective);
    renderAll();
    await loadVersions();
    const q = new URLSearchParams(location.search);
    if (q.get('saved')) status(q.get('reset') ? `Reset done: version <b>${esc(q.get('saved'))}</b> uses the shipped defaults.` : `Saved as version <b>${esc(q.get('saved'))}</b>. New predictions use it.`, 'ok');
    if (q.get('activated')) status(`Version <b>${esc(q.get('activated'))}</b> is active.`, 'ok');
    if (pendingFocus) { const p = pendingFocus; pendingFocus = null; focusFamily(p.fid, p.section); }
  }

  function init() {
    const rootEl = $('rules-settings-root');
    if (!rootEl || !API) return;
    rootEl.addEventListener('input', onInput);
    rootEl.addEventListener('change', (ev) => { if (ev.target.dataset && ev.target.dataset.act === 'comp-add') onSelect(ev); else onInput(ev); });
    $('family-table').addEventListener('click', onClick);
    $('family-table').addEventListener('toggle', onToggle, true);
    $('family-filter').addEventListener('input', renderFamilies);
    $('component-filter').addEventListener('input', renderComponents);
    $('btn-validate').addEventListener('click', validate);
    $('btn-save').addEventListener('click', save);
    $('btn-reset').addEventListener('click', reset);
    $('btn-discard').addEventListener('click', discard);
    document.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-edit-rules]');
      if (!b) return;
      ev.preventDefault();
      focusFamily(b.dataset.editRules, b.dataset.section || '');
    });
    root.addEventListener('beforeunload', (ev) => {
      if (!root.__rulesLeaving && isDirty()) { ev.preventDefault(); ev.returnValue = ''; }
    });
    const q = new URLSearchParams(location.search);
    if (q.get('rfam')) pendingFocus = { fid: q.get('rfam'), section: q.get('rsec') || '' };
    load();
  }

  root.RulesEditor = { focusFamily, isDirty };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})(typeof window !== 'undefined' ? window : globalThis);
