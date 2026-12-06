/**
 * static/js/report_editor.js
 * ===========================
 * Report editor page (templates/analyzer/report_editor.html), CRI and CRIN.
 *
 * Predictions are applied by default. For every field that has a prediction different from the
 * report's own text, a switch ("Apply") is on; switching it off cancels that change and keeps the
 * report's text. Editing a value by hand makes it a custom value. "Reset changes" and "Apply
 * all predictions" in the toolbar act on every field at once. What the editor shows is exactly
 * what is written into the Word file on download.
 *
 * Layout: a toolbar (reviewer, apply/reset all, filter), a particle navigator, and one collapsible
 * card per particle: a table with Field, Original report, Report output and Apply.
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

  /** Move the item at `from` so that it ends up at index `to` (drag and drop). */
  function reorderItem(list, from, to) {
    if (from === to || from < 0 || to < 0 || from >= list.length || to >= list.length) return list;
    const out = list.slice();
    const [item] = out.splice(from, 1);
    out.splice(to, 0, item);
    return out;
  }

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
    originalValue, predictedValue, normalize, addItem, removeItem, moveItem, reorderItem, hasValue, downloadPayload, escapeHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ReportEditor = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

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

  const FIELD_INPUT = 'w-full rounded-md border px-3 py-1.5 text-sm outline-none focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007]';

  /** Colour of an output control: blue = prediction applied, amber = edited by hand, white = report text. */
  function tone(p, key) {
    const s = fieldStatus(p, key);
    if (s === 'applied') return 'bg-blue-50 border-blue-200 text-blue-900';
    if (s === 'custom') return 'bg-amber-50 border-amber-300 text-slate-900';
    return 'bg-white border-slate-300 text-slate-900';
  }

  const showValue = (v) => escapeHtml(Array.isArray(v) ? v.join(', ') : v);

  /** The Apply switch: only for fields where the prediction differs from the report (or was edited). */
  function toggleHtml(p, pi, key) {
    if (!hasChange(p, key)) return '';
    const on = p.modes[key] === 'prediction';
    return `<button type="button" role="switch" aria-checked="${on}" aria-label="Apply the predicted change"
        title="${on ? 'Applied: click to keep the report text' : 'Cancelled: click to apply the prediction'}"
        data-act="switch" data-p="${pi}" data-f="${key}"
        class="relative inline-block w-11 h-6 rounded-full transition-colors ${on ? 'bg-blue-600' : 'bg-slate-300'}">
        <span class="absolute top-0.5 ${on ? 'left-[22px]' : 'left-0.5'} w-5 h-5 rounded-full bg-white shadow transition-all"></span>
      </button>`;
  }

  /** Line under an output control: the prediction that was cancelled, or links back from a custom value. */
  function hintHtml(p, pi, key) {
    if (!hasChange(p, key)) return '';
    const m = p.modes[key];
    if (m === 'original') {
      return `<span class="text-slate-500">Prediction not applied: ${showValue(predictedValue(p, key))}</span>`;
    }
    if (m === 'custom') {
      return `<span class="text-slate-500">Prediction: ${showValue(predictedValue(p, key))}</span>
        <button type="button" class="ml-2 underline font-semibold text-blue-800" data-act="use-pred" data-p="${pi}" data-f="${key}">Use prediction</button>
        <button type="button" class="ml-2 underline font-semibold text-slate-600" data-act="use-orig" data-p="${pi}" data-f="${key}">Keep report text</button>`;
    }
    return '';
  }

  function originalHtml(p, f) {
    const v = originalValue(p, f.key);
    if (!hasValue(v)) return `<div class="${FIELD_INPUT} bg-white border-slate-300 min-h-[34px] text-slate-400">&nbsp;</div>`;
    if (f.list) {
      return `<div class="flex flex-wrap gap-1.5">${v.map((x) => `<span class="inline-flex items-center rounded-md border border-slate-300 bg-white px-2 py-1 text-xs text-slate-700">${escapeHtml(x)}</span>`).join('')}</div>`;
    }
    return `<div class="${FIELD_INPUT} bg-white border-slate-300 text-slate-700 min-h-[34px] break-words whitespace-pre-wrap">${escapeHtml(v)}</div>`;
  }

  function listOutput(p, pi, f) {
    const chips = (p.values[f.key] || []).map((v, i) => `<span draggable="true" data-chip="${pi}:${f.key}:${i}"
        class="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-white pl-1 pr-1.5 py-1 text-xs font-medium text-blue-900 shadow-sm">
        <button type="button" data-act="grip" data-p="${pi}" data-f="${f.key}" data-i="${i}" title="Drag to reorder, or press the arrow keys" aria-label="Reorder ${escapeHtml(v)}"
                class="cursor-grab text-slate-400 hover:text-slate-700 leading-none"><span class="material-symbols-outlined text-[14px] align-middle">drag_indicator</span></button>
        <span>${escapeHtml(v)}</span>
        <button type="button" title="Remove" aria-label="Remove ${escapeHtml(v)}" data-act="remove" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="px-0.5 text-sm leading-none text-slate-400 hover:text-red-600">&times;</button>
      </span>`).join('');
    return `<div class="rounded-md border p-2 ${tone(p, f.key)}" data-box="${pi}:${f.key}">
      <div class="flex flex-wrap gap-1.5">${chips || '<span class="text-xs text-slate-400 px-1 py-1">Nothing selected.</span>'}</div>
      <div class="flex items-center gap-2 mt-2">
        <input type="text" list="${f.options || ''}" class="flex-1 min-w-0 bg-white border border-slate-300 rounded-md px-2.5 py-1.5 text-xs focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none" placeholder="Type to add..." aria-label="Add to ${escapeHtml(f.label)}" data-add-input="${pi}:${f.key}">
        <button type="button" class="text-xs font-semibold text-slate-700 hover:text-[#ED0007] shrink-0" data-act="add" data-p="${pi}" data-f="${f.key}">+ Add</button>
      </div>
    </div>`;
  }

  function textOutput(p, pi, f) {
    const cls = `${FIELD_INPUT} ${tone(p, f.key)}`;
    if (f.multiline) {
      return `<textarea rows="2" placeholder="Enter remarks (optional)" class="${cls}" data-text="${pi}:${f.key}">${escapeHtml(p.values[f.key])}</textarea>`;
    }
    return `<input type="text" ${f.options ? `list="${f.options}"` : ''} class="${cls}" value="${escapeHtml(p.values[f.key])}" data-text="${pi}:${f.key}">`;
  }

  const GRID = 'md:grid-cols-[220px_minmax(0,1fr)_minmax(0,1.2fr)_64px]';

  function fieldHtml(p, pi, f) {
    // An empty remarks row is one wide input, as in the report.
    const wide = f.multiline && !hasValue(originalValue(p, f.key));
    return `<div class="grid ${GRID} gap-x-4 gap-y-2 items-start px-4 py-3 border-t border-slate-200" data-field="${f.key}">
      <div class="flex items-start gap-2.5 pt-1.5">
        <span class="material-symbols-outlined text-[18px] text-slate-500">${f.icon}</span>
        <span class="text-sm font-semibold text-slate-800 leading-snug">${escapeHtml(f.label)}</span>
      </div>
      ${wide ? '' : `<div><span class="md:hidden text-[10px] font-semibold uppercase text-slate-400">Original report</span>${originalHtml(p, f)}</div>`}
      <div class="${wide ? 'md:col-span-2' : ''}">
        <span class="md:hidden text-[10px] font-semibold uppercase text-slate-400">Report output</span>
        ${f.list ? listOutput(p, pi, f) : textOutput(p, pi, f)}
        <div class="mt-1 text-[11px] leading-relaxed" data-hint="${pi}:${f.key}">${hintHtml(p, pi, f.key)}</div>
      </div>
      <div class="md:text-center pt-1.5" data-switch="${pi}:${f.key}">${toggleHtml(p, pi, f.key)}</div>
    </div>`;
  }

  function countPill(n) {
    return n ? `${n} change${n > 1 ? 's' : ''} selected` : 'no changes';
  }

  function countClass(n) {
    return `ml-auto text-xs font-semibold rounded-full px-3 py-1 border ${n ? 'text-blue-800 bg-blue-50 border-blue-200' : 'text-slate-500 bg-white border-slate-200'}`;
  }

  function particleCard(p, pi) {
    const n = changeCount(state, pi);
    const open = !collapsed[pi];
    return `<section class="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden" data-particle="${pi}" id="re-particle-${pi}">
      <header class="flex flex-wrap items-center gap-3 px-4 py-3.5 cursor-pointer"
              role="button" tabindex="0" aria-expanded="${open}" data-act="toggle" data-p="${pi}">
        <span class="material-symbols-outlined text-slate-500 text-[22px]">${open ? 'expand_more' : 'chevron_right'}</span>
        <span class="text-lg font-bold text-slate-900">${escapeHtml(p.label || `Particle ${pi + 1}`)}</span>
        ${p.decision ? `<span class="text-[11px] text-slate-600 bg-slate-50 border border-slate-200 rounded-full px-2.5 py-0.5">${escapeHtml(p.decision)}</span>` : ''}
        <span class="text-xs font-medium ${p.inReportTable ? 'text-emerald-700' : 'text-amber-700'}">
          ${p.inReportTable ? 'fills its Particle Details table' : 'summary table at the end'}</span>
        <span class="${countClass(n)}" data-count="${pi}">${countPill(n)}</span>
      </header>
      ${open ? `<div class="border-t border-slate-200">
        <div class="hidden md:grid ${GRID} gap-x-4 px-4 py-2 bg-slate-50 text-xs font-semibold text-slate-600">
          <span>Field</span><span>Original report</span><span>Report output</span><span class="text-center">Apply</span>
        </div>
        ${FIELDS.map((f) => fieldHtml(p, pi, f)).join('')}
      </div>` : ''}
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

  /** Redraw one field's switch, hint and colour without losing the text cursor. */
  function refreshField(pi, key) {
    const p = state[pi];
    const set = (sel, html) => { const el = document.querySelector(`[${sel}="${pi}:${key}"]`); if (el) el.innerHTML = html; };
    set('data-switch', toggleHtml(p, pi, key));
    set('data-hint', hintHtml(p, pi, key));
    const inp = document.querySelector(`[data-text="${pi}:${key}"]`);
    if (inp) inp.className = `${FIELD_INPUT} ${tone(p, key)}`;
    updateCounters();
    const count = document.querySelector(`[data-count="${pi}"]`);
    if (count) {
      const n = changeCount(state, pi);
      count.textContent = countPill(n);
      count.className = countClass(n);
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
    if (act === 'grip') return;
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

  let dragFrom = null;

  function onDragStart(ev) {
    const chip = ev.target.closest && ev.target.closest('[data-chip]');
    if (!chip) return;
    dragFrom = chip.dataset.chip;
    if (ev.dataTransfer) { ev.dataTransfer.effectAllowed = 'move'; ev.dataTransfer.setData('text/plain', dragFrom); }
  }

  function onDragOver(ev) {
    const chip = ev.target.closest && ev.target.closest('[data-chip]');
    if (chip && dragFrom) ev.preventDefault();
  }

  function onDrop(ev) {
    const chip = ev.target.closest && ev.target.closest('[data-chip]');
    if (!chip || !dragFrom) return;
    ev.preventDefault();
    const [pa, ka, ia] = dragFrom.split(':');
    const [pb, kb, ib] = chip.dataset.chip.split(':');
    dragFrom = null;
    if (pa !== pb || ka !== kb) return;
    const p = state[Number(pa)];
    setValue(p, ka, reorderItem(p.values[ka], Number(ia), Number(ib)));
    render();
  }

  function onGripKey(ev) {
    const g = ev.target.closest && ev.target.closest('button[data-act="grip"]');
    if (!g) return false;
    const delta = { ArrowLeft: -1, ArrowUp: -1, ArrowRight: 1, ArrowDown: 1 }[ev.key];
    if (!delta) return false;
    ev.preventDefault();
    const pi = Number(g.dataset.p);
    const key = g.dataset.f;
    const i = Number(g.dataset.i);
    const p = state[pi];
    const moved = moveItem(p.values[key], i, delta);
    if (moved === p.values[key]) return true;
    setValue(p, key, moved);
    render();
    const again = document.querySelector(`button[data-act="grip"][data-p="${pi}"][data-f="${key}"][data-i="${i + delta}"]`);
    if (again) again.focus();
    return true;
  }

  function onKey(ev) {
    if (onGripKey(ev)) return;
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
    host.addEventListener('dragstart', onDragStart);
    host.addEventListener('dragover', onDragOver);
    host.addEventListener('drop', onDrop);
    const xt = document.getElementById('re-explain-toggle');
    if (xt) xt.addEventListener('click', () => {
      const ex = document.getElementById('re-explain');
      const open = ex.classList.toggle('hidden') === false;
      xt.setAttribute('aria-expanded', String(open));
    });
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
