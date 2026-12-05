/**
 * static/js/report_editor.js
 * ===========================
 * Report editor page (templates/analyzer/report_editor.html), CRI and CRIN.
 *
 * Predictions are applied by default. For every field that has a prediction different from the
 * report's own text, a switch ("Apply") is on; switching it off cancels that change and keeps the
 * report's text. Editing a value by hand makes it a custom value. "Cancel all changes" and "Apply
 * all predictions" in the toolbar act on every field at once. What the editor shows is exactly
 * what is written into the Word file on download.
 *
 * Layout: sticky toolbar with the change counter, a particle navigator, a filter box, and one
 * collapsible card per particle (editor on the left, report text and prediction on the right).
 *
 * Pure helpers are exported under Node for tests/js/report_editor.test.mjs; the DOM code runs
 * only in the browser.
 */
(function (root) {
  'use strict';

  const FIELDS = [
    { key: 'chemistry', label: 'Chemistry', list: false, options: 're-opt-families', icon: 'science' },
    { key: 'surface_coating', label: 'Surface coating', list: false, icon: 'format_paint' },
    { key: 'injector_source', label: 'Probable injector material source', list: true, options: 're-opt-components', icon: 'settings_input_component' },
    { key: 'indirect_source', label: 'Probable indirect material source', list: false, icon: 'account_tree' },
    { key: 'pump_source', label: 'Probable source from pump', list: false, icon: 'water_pump' },
    { key: 'external_source', label: 'Probable external material source', list: true, options: 're-opt-external', icon: 'output' },
    { key: 'remarks', label: 'Remarks', list: false, multiline: true, icon: 'notes' },
  ];

  function escapeHtml(str) {
    return String(str === undefined || str === null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function clone(v) { return JSON.parse(JSON.stringify(v === undefined ? null : v)); }

  function hasValue(v) {
    return Array.isArray(v) ? v.length > 0 : String(v === undefined || v === null ? '' : v).trim() !== '';
  }

  /** Comparable form of a value (case, spacing and list order kept apart from content). */
  function normalize(v) {
    const items = Array.isArray(v) ? v : [v];
    return items.map((x) => String(x === undefined || x === null ? '' : x).replace(/\s+/g, ' ').trim().toLowerCase())
      .filter(Boolean).join('|');
  }

  function splitList(text) {
    return String(text || '').split(/[,;\n]/).map((s) => s.trim()).filter(Boolean);
  }

  function def(key) { return FIELDS.find((f) => f.key === key); }

  function listify(v) { return Array.isArray(v) ? v.slice() : (hasValue(v) ? [String(v)] : []); }

  /** The report's own value of a field: the exact cell text (lists: its items). */
  function originalValue(p, key) {
    const fv = (p.fields || {})[key] || {};
    const f = def(key);
    const raw = fv.original !== undefined ? fv.original : fv.report;
    if (f && f.list) return Array.isArray(raw) ? raw.slice() : splitList(raw);
    return raw === undefined || raw === null ? '' : String(Array.isArray(raw) ? raw.join(', ') : raw);
  }

  /** The predicted value of a field (empty when the model has none). */
  function predictedValue(p, key) {
    const raw = ((p.fields || {})[key] || {}).predicted;
    const f = def(key);
    if (f && f.list) return listify(raw);
    return raw === undefined || raw === null ? '' : String(Array.isArray(raw) ? raw.join(', ') : raw);
  }

  /** True when the prediction exists and differs from what the report says. */
  function hasChange(p, key) {
    const pred = predictedValue(p, key);
    return hasValue(pred) && normalize(pred) !== normalize(originalValue(p, key));
  }

  /** Editable state from the server form. Predicted changes start applied. */
  function initialState(form) {
    const particles = Array.isArray(form && form.particles) ? form.particles : [];
    return particles.map((p) => {
      const part = { key: p.key, label: p.label, decision: p.decision, inReportTable: !!p.inReportTable,
        fields: clone(p.fields || {}), values: {}, modes: {} };
      FIELDS.forEach((f) => {
        part.modes[f.key] = hasChange(part, f.key) ? 'prediction' : 'original';
        part.values[f.key] = part.modes[f.key] === 'prediction' ? predictedValue(part, f.key) : originalValue(part, f.key);
      });
      return part;
    });
  }

  /** Switch a field to 'prediction' (apply), 'original' (cancel the change) or leave it 'custom'. */
  function setMode(p, key, mode) {
    p.modes[key] = mode;
    if (mode === 'prediction') p.values[key] = predictedValue(p, key);
    if (mode === 'original') p.values[key] = originalValue(p, key);
  }

  function setValue(p, key, value) {
    p.values[key] = value;
    p.modes[key] = 'custom';
  }

  /** Does the value that will be written differ from the report's own text? */
  function isChanged(p, key) {
    return normalize(p.values[key]) !== normalize(originalValue(p, key));
  }

  function changeCount(state, index) {
    let n = 0;
    state.forEach((p, i) => {
      if (index !== undefined && i !== index) return;
      FIELDS.forEach((f) => { if (isChanged(p, f.key)) n += 1; });
    });
    return n;
  }

  function setAll(state, mode) {
    state.forEach((p) => FIELDS.forEach((f) => {
      if (mode === 'prediction' ? hasChange(p, f.key) : p.modes[f.key] !== 'original') setMode(p, f.key, mode);
    }));
  }

  function addItem(list, item) {
    const v = String(item || '').trim();
    if (!v || list.some((x) => x.toLowerCase() === v.toLowerCase())) return list;
    return list.concat([v]);
  }

  function removeItem(list, index) { return list.filter((_, i) => i !== index); }

  function moveItem(list, index, delta) {
    const j = index + delta;
    if (j < 0 || j >= list.length) return list;
    const out = list.slice();
    [out[index], out[j]] = [out[j], out[index]];
    return out;
  }

  /** Status of a field: applied | cancelled | custom | same | empty. */
  function fieldStatus(p, key) {
    if (p.modes[key] === 'custom') return isChanged(p, key) ? 'custom' : 'same';
    if (hasChange(p, key)) return p.modes[key] === 'prediction' ? 'applied' : 'cancelled';
    return hasValue(originalValue(p, key)) ? 'same' : 'empty';
  }

  /** Body of the download request. */
  function downloadPayload(analysisId, reviewer, state) {
    return {
      analysisId,
      reviewer: String(reviewer || '').trim(),
      particles: state.map((p) => ({ key: p.key, label: p.label, fields: clone(p.values) })),
    };
  }

  const api = { FIELDS, initialState, hasChange, isChanged, changeCount, setMode, setValue, setAll, fieldStatus,
    originalValue, predictedValue, normalize, addItem, removeItem, moveItem, hasValue, downloadPayload, escapeHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ReportEditor = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

  const STATUS = {
    applied: ['Change applied', 'bg-blue-50 text-blue-800 border-blue-200'],
    cancelled: ['Change cancelled', 'bg-slate-100 text-slate-600 border-slate-300'],
    custom: ['Edited by you', 'bg-amber-50 text-amber-800 border-amber-300'],
    same: ['No change', 'bg-emerald-50 text-emerald-800 border-emerald-200'],
    empty: ['Empty', 'bg-white text-slate-400 border-slate-200'],
  };

  let form = null;
  let state = [];
  let collapsed = {};

  function csrf() {
    const el = document.querySelector('input[name="csrfmiddlewaretoken"]');
    if (el) return el.value;
    const c = document.cookie.split('; ').find((r) => r.startsWith('csrftoken='));
    return c ? decodeURIComponent(c.split('=')[1]) : '';
  }

  function status(msg, kind) {
    const el = document.getElementById('re-status');
    if (!el) return;
    el.textContent = msg || '';
    el.className = `text-sm rounded-lg px-4 py-3 mt-4 ${kind === 'error' ? 'bg-red-50 text-red-800 border border-red-200'
      : 'bg-emerald-50 text-emerald-800 border border-emerald-200'}`;
    el.classList.toggle('hidden', !msg);
  }

  function badge(p, key) {
    const [text, cls] = STATUS[fieldStatus(p, key)] || STATUS.empty;
    return `<span class="inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold uppercase tracking-wide ${cls}">${text}</span>`;
  }

  /** The Apply switch: only for fields where the prediction differs from the report (or was edited). */
  function toggleHtml(p, pi, key) {
    const canToggle = hasChange(p, key);
    if (!canToggle) return '';
    const on = p.modes[key] === 'prediction';
    return `<button type="button" role="switch" aria-checked="${on}" aria-label="Apply the predicted change"
        data-act="switch" data-p="${pi}" data-f="${key}"
        class="inline-flex items-center gap-2 text-[11px] font-semibold ${on ? 'text-blue-800' : 'text-slate-500'}">
        <span>${on ? 'Apply' : 'Cancelled'}</span>
        <span class="relative inline-block w-9 h-5 rounded-full transition-colors ${on ? 'bg-blue-600' : 'bg-slate-300'}">
          <span class="absolute top-0.5 ${on ? 'left-[18px]' : 'left-0.5'} w-4 h-4 rounded-full bg-white shadow transition-all"></span>
        </span>
      </button>`;
  }

  function listChips(p, pi, f) {
    const items = (p.values[f.key] || []).map((v, i) => `<span class="inline-flex items-center gap-1 rounded-full border border-slate-200 bg-slate-50 pl-2.5 pr-1 py-1 text-xs text-slate-800">
        <span class="text-[10px] font-bold text-slate-400">${i + 1}</span>
        <span>${escapeHtml(v)}</span>
        <span class="inline-flex items-center">
          <button type="button" title="Move up" aria-label="Move up" data-act="up" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="px-0.5 text-[10px] text-slate-400 hover:text-slate-800">&#9650;</button>
          <button type="button" title="Move down" aria-label="Move down" data-act="down" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="px-0.5 text-[10px] text-slate-400 hover:text-slate-800">&#9660;</button>
          <button type="button" title="Remove" aria-label="Remove" data-act="remove" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="px-1 text-sm leading-none text-slate-400 hover:text-red-600">&times;</button>
        </span>
      </span>`).join('');
    return `<div class="flex flex-wrap gap-1.5">${items || '<span class="text-xs text-slate-400">Nothing selected.</span>'}</div>
      <div class="flex gap-1.5 mt-2">
        <input type="text" list="${f.options || ''}" class="flex-1 min-w-0 border border-slate-300 rounded-md px-2.5 py-1.5 text-xs focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none" placeholder="Type to add..." data-add-input="${pi}:${f.key}">
        <button type="button" class="btn-outline text-xs shrink-0" data-act="add" data-p="${pi}" data-f="${f.key}">
          <span class="material-symbols-outlined text-[15px]">add</span><span>Add</span>
        </button>
      </div>`;
  }

  function textInput(p, pi, f) {
    const cls = 'border border-slate-300 rounded-md px-2.5 py-1.5 text-xs w-full focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none';
    if (f.multiline) {
      return `<textarea rows="2" class="${cls}" data-text="${pi}:${f.key}">${escapeHtml(p.values[f.key])}</textarea>`;
    }
    return `<input type="text" ${f.options ? `list="${f.options}"` : ''} class="${cls}" value="${escapeHtml(p.values[f.key])}" data-text="${pi}:${f.key}">`;
  }

  function referencePanel(p, pi, f) {
    const orig = originalValue(p, f.key);
    const pred = predictedValue(p, f.key);
    const show = (v) => escapeHtml(Array.isArray(v) ? v.join(', ') : v);
    const origHtml = `<div class="text-slate-600"><span class="font-semibold">In report:</span> ${hasValue(orig) ? show(orig) : '<span class="text-slate-400">empty</span>'}</div>`;
    const predHtml = hasValue(pred)
      ? `<div class="text-blue-800"><span class="font-semibold">Prediction:</span> ${show(pred)}</div>` : '';
    const custom = p.modes[f.key] === 'custom' && hasChange(p, f.key)
      ? `<div class="pt-1 flex gap-3">
           <button type="button" class="underline font-semibold text-blue-800" data-act="use-pred" data-p="${pi}" data-f="${f.key}">Use prediction</button>
           <button type="button" class="underline font-semibold text-slate-600" data-act="use-orig" data-p="${pi}" data-f="${f.key}">Keep report text</button>
         </div>` : '';
    if (!hasValue(orig) && !hasValue(pred)) return '';
    return `<div class="rounded-md bg-slate-50 border border-slate-200 px-2.5 py-2 text-[11px] leading-relaxed space-y-1">${origHtml}${predHtml}${custom}</div>`;
  }

  function fieldHtml(p, pi, f) {
    return `<div class="grid lg:grid-cols-[minmax(0,1fr)_280px] gap-3 px-4 py-3 border-t border-slate-100" data-field="${f.key}">
      <div class="min-w-0">
        <div class="flex items-center gap-2 mb-1.5">
          <span class="material-symbols-outlined text-[16px] text-slate-400">${f.icon}</span>
          <span class="text-xs font-semibold text-slate-800">${escapeHtml(f.label)}</span>
          <span data-status="${pi}:${f.key}">${badge(p, f.key)}</span>
          <span class="ml-auto" data-switch="${pi}:${f.key}">${toggleHtml(p, pi, f.key)}</span>
        </div>
        ${f.list ? listChips(p, pi, f) : textInput(p, pi, f)}
      </div>
      <div data-ref="${pi}:${f.key}">${referencePanel(p, pi, f)}</div>
    </div>`;
  }

  function particleCard(p, pi) {
    const n = changeCount(state, pi);
    return `<section class="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden" data-particle="${pi}" id="re-particle-${pi}">
      <header class="flex flex-wrap items-center gap-3 px-4 py-3 bg-slate-50 border-b border-slate-200 cursor-pointer"
              role="button" tabindex="0" aria-expanded="${collapsed[pi] ? 'false' : 'true'}" data-act="toggle" data-p="${pi}">
        <span class="material-symbols-outlined text-slate-400 text-[20px]">${collapsed[pi] ? 'chevron_right' : 'expand_more'}</span>
        <span class="text-sm font-bold text-slate-900">${escapeHtml(p.label || `Particle ${pi + 1}`)}</span>
        ${p.decision ? `<span class="text-[11px] text-slate-600 bg-white border border-slate-200 rounded-full px-2 py-0.5">${escapeHtml(p.decision)}</span>` : ''}
        <span class="text-[11px] ${p.inReportTable ? 'text-emerald-700' : 'text-amber-700'}">
          ${p.inReportTable ? 'fills its Particle Details table' : 'summary table at the end'}</span>
        <span class="ml-auto text-[11px] font-semibold rounded-full px-2 py-0.5 border ${n ? 'text-blue-800 bg-blue-50 border-blue-200' : 'text-slate-500 bg-white border-slate-200'}">${n ? `${n} change${n > 1 ? 's' : ''}` : 'no changes'}</span>
      </header>
      <div class="${collapsed[pi] ? 'hidden' : ''}">${collapsed[pi] ? '' : FIELDS.map((f) => fieldHtml(p, pi, f)).join('')}</div>
    </section>`;
  }

  function matchesFilter(p, q) {
    if (!q) return true;
    const hay = [p.label, JSON.stringify(p.values), JSON.stringify(p.fields)].join(' ').toLowerCase();
    return hay.includes(q);
  }

  function updateCounters() {
    const total = changeCount(state);
    const c = document.getElementById('re-changes-count');
    if (c) {
      c.textContent = total ? `${total} change${total > 1 ? 's' : ''} will be written` : 'No changes: the report keeps its own text';
      c.className = `text-xs font-semibold ${total ? 'text-blue-800' : 'text-slate-400'}`;
    }
    state.forEach((p, pi) => {
      const chip = document.querySelector(`[data-jump="${pi}"] .re-dot`);
      if (chip) chip.classList.toggle('hidden', !changeCount(state, pi));
    });
  }

  function render() {
    const host = document.getElementById('re-particles');
    if (!host) return;
    const q = (document.getElementById('re-filter') || { value: '' }).value.trim().toLowerCase();
    const shown = state.map((p, pi) => ({ p, pi })).filter(({ p }) => matchesFilter(p, q));
    host.innerHTML = state.length
      ? (shown.length ? shown.map(({ p, pi }) => particleCard(p, pi)).join('')
        : `<p class="text-sm text-slate-500 bg-white border border-slate-200 rounded-lg p-4">No particle matches "${escapeHtml(q)}".</p>`)
      : '<p class="text-sm text-slate-500 bg-white border border-slate-200 rounded-lg p-4">No particles found in this report.</p>';
    const nav = document.getElementById('re-tabs');
    if (nav) {
      nav.innerHTML = state.map((p, pi) => `<button type="button" data-jump="${pi}" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border border-slate-200 bg-white text-xs text-slate-700 hover:border-[#ED0007]">
          <span class="font-semibold">${escapeHtml(p.label || `Particle ${pi + 1}`)}</span>
          <span class="re-dot w-1.5 h-1.5 rounded-full bg-blue-600 ${changeCount(state, pi) ? '' : 'hidden'}"></span>
        </button>`).join('');
      nav.classList.toggle('hidden', state.length < 2);
    }
    updateCounters();
    const hasChanges = state.some((p) => FIELDS.some((f) => hasChange(p, f.key)));
    ['re-cancel-all', 're-apply-all'].forEach((id) => {
      const b = document.getElementById(id);
      if (b) b.disabled = !hasChanges;
    });
    const dl = document.getElementById('re-download');
    if (dl) dl.disabled = !state.length;
  }

  /** Redraw one field's badge, switch and reference panel without losing the text cursor. */
  function refreshField(pi, key) {
    const f = def(key);
    const set = (sel, html) => { const el = document.querySelector(`[${sel}="${pi}:${key}"]`); if (el) el.innerHTML = html; };
    set('data-status', badge(state[pi], key));
    set('data-switch', toggleHtml(state[pi], pi, key));
    set('data-ref', referencePanel(state[pi], pi, f));
    updateCounters();
    const count = document.querySelector(`#re-particle-${pi} header .ml-auto`);
    if (count) {
      const n = changeCount(state, pi);
      count.textContent = n ? `${n} change${n > 1 ? 's' : ''}` : 'no changes';
      count.className = `ml-auto text-[11px] font-semibold rounded-full px-2 py-0.5 border ${n ? 'text-blue-800 bg-blue-50 border-blue-200' : 'text-slate-500 bg-white border-slate-200'}`;
    }
  }

  function toggleParticle(pi) {
    collapsed[pi] = !collapsed[pi];
    render();
  }

  function onClick(ev) {
    const b = ev.target.closest('button[data-act], header[data-act]');
    if (!b) return;
    const act = b.dataset.act;
    if (act === 'toggle') { toggleParticle(Number(b.dataset.p)); return; }
    const pi = Number(b.dataset.p);
    const key = b.dataset.f;
    const p = state[pi];
    const list = p.values[key];
    const i = Number(b.dataset.i);
    if (act === 'switch') setMode(p, key, p.modes[key] === 'prediction' ? 'original' : 'prediction');
    if (act === 'use-pred') setMode(p, key, 'prediction');
    if (act === 'use-orig') setMode(p, key, 'original');
    if (act === 'remove') setValue(p, key, removeItem(list, i));
    if (act === 'up') setValue(p, key, moveItem(list, i, -1));
    if (act === 'down') setValue(p, key, moveItem(list, i, 1));
    if (act === 'add') {
      const inp = document.querySelector(`[data-add-input="${pi}:${key}"]`);
      setValue(p, key, addItem(list, inp ? inp.value : ''));
    }
    render();
  }

  function onNav(ev) {
    const b = ev.target.closest('button[data-jump]');
    if (!b) return;
    const pi = Number(b.dataset.jump);
    collapsed[pi] = false;
    render();
    const el = document.getElementById(`re-particle-${pi}`);
    if (el && el.scrollIntoView) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }

  function onInput(ev) {
    const t = ev.target.dataset && ev.target.dataset.text;
    if (!t) return;
    const [pi, key] = t.split(':');
    setValue(state[Number(pi)], key, ev.target.value);
    refreshField(Number(pi), key);
  }

  function onKey(ev) {
    if ((ev.key === 'Enter' || ev.key === ' ') && ev.target && ev.target.dataset && ev.target.dataset.act === 'toggle') {
      ev.preventDefault();
      toggleParticle(Number(ev.target.dataset.p));
      return;
    }
    if (ev.key !== 'Enter' || !ev.target.dataset || !ev.target.dataset.addInput) return;
    ev.preventDefault();
    const [pi, key] = ev.target.dataset.addInput.split(':');
    const p = state[Number(pi)];
    setValue(p, key, addItem(p.values[key], ev.target.value));
    render();
  }

  function fillOptions(opts) {
    const put = (id, values) => {
      const el = document.getElementById(id);
      if (el) el.innerHTML = (values || []).map((v) => `<option value="${escapeHtml(v)}"></option>`).join('');
    };
    put('re-opt-components', opts.components);
    put('re-opt-families', opts.families);
    put('re-opt-external', opts.externalSources);
  }

  function rootEl() { return document.getElementById('report-editor-root'); }

  function latestResult() {
    try {
      return JSON.parse(sessionStorage.getItem(rootEl().dataset.storageKey) || 'null') || {};
    } catch (e) { return {}; }
  }

  /** Id the Word file is stored under (differs from the result's id after "Re-Predict All"). */
  function storedId(result) {
    return (result.reportSource && result.reportSource.storedId) || result.analysisId;
  }

  async function prefill(file) {
    const r = rootEl();
    const result = latestResult();
    const payload = { analysisId: storedId(result), result };
    let res;
    if (file) {
      const fd = new FormData();
      fd.append('payload', JSON.stringify(payload));
      fd.append('file', file);
      res = await fetch(r.dataset.prefillUrl, { method: 'POST', headers: { 'X-CSRFToken': csrf() }, body: fd });
    } else {
      res = await fetch(r.dataset.prefillUrl, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() }, body: JSON.stringify(payload),
      });
    }
    const data = await res.json().catch(() => ({}));
    const up = document.getElementById('re-upload');
    if (!res.ok) {
      if (up) up.classList.toggle('hidden', !data.needsUpload);
      status(data.error || 'The editor could not be loaded.', 'error');
      return;
    }
    if (up) up.classList.add('hidden');
    form = data;
    state = initialState(form);
    collapsed = {};
    fillOptions(form.options || {});
    const f = document.getElementById('re-file');
    if (f) f.textContent = form.filename || '';
    const rw = document.getElementById('re-reviewer-wrap');
    if (rw && form.reviewerFromSignIn) rw.classList.add('hidden');
    const ex = document.getElementById('re-explain');
    if (ex) ex.classList.remove('hidden');
    status('', '');
    render();
  }

  async function download() {
    const r = rootEl();
    const reviewer = (document.getElementById('re-reviewer') || {}).value || '';
    const written = changeCount(state);
    const res = await fetch(r.dataset.downloadUrl, {
      method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
      body: JSON.stringify(downloadPayload(form.analysisId, reviewer, state)),
    });
    if (!res.ok) {
      const d = await res.json().catch(() => ({}));
      status(d.error || 'The report could not be created.', 'error');
      return;
    }
    const blob = await res.blob();
    const cd = res.headers.get('Content-Disposition') || '';
    const m = /filename="([^"]+)"/.exec(cd);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = m ? m[1] : 'report - EDAX predictions.docx';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
    status(`Report downloaded with ${written} change${written === 1 ? '' : 's'}.`, 'ok');
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!rootEl()) return;
    const host = document.getElementById('re-particles');
    host.addEventListener('click', onClick);
    host.addEventListener('input', onInput);
    host.addEventListener('keydown', onKey);
    document.getElementById('re-tabs').addEventListener('click', onNav);
    document.getElementById('re-download').addEventListener('click', () => { download().catch((e) => status(String(e), 'error')); });
    document.getElementById('re-cancel-all').addEventListener('click', () => { setAll(state, 'original'); render(); });
    document.getElementById('re-apply-all').addEventListener('click', () => { setAll(state, 'prediction'); render(); });
    document.getElementById('re-filter').addEventListener('input', render);
    const up = document.getElementById('re-upload-file');
    if (up) up.addEventListener('change', () => { if (up.files[0]) prefill(up.files[0]).catch((e) => status(String(e), 'error')); });
    if (!latestResult().analysisId) {
      status('No prediction found. Upload and predict a Word report first.', 'error');
      return;
    }
    prefill().catch((e) => status(String(e), 'error'));
  });
})(typeof window !== 'undefined' ? window : globalThis);
