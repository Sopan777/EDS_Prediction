/**
 * static/js/report_editor.js
 * ===========================
 * Report editor page (templates/analyzer/report_editor.html), CRI and CRIN.
 *
 * Layout: a sticky toolbar, a particle navigator (chips with an edited marker), a filter box,
 * and one card per particle. Each field row shows the editor in the left column and the report
 * value next to the predicted value in a narrow reference panel on the right, so the value that
 * will be written is always the one in the editor. Cards can be collapsed.
 *
 * Pure helpers are exported under Node for tests/js/report_editor.test.mjs; the DOM code runs
 * only in the browser.
 */
(function (root) {
  'use strict';

  const FIELDS = [
    { key: 'chemistry', label: 'Chemistry', short: 'Chemistry', list: false, options: 're-opt-families', icon: 'science' },
    { key: 'surface_coating', label: 'Surface coating', short: 'Coating', list: false, icon: 'format_paint' },
    { key: 'injector_source', label: 'Probable injector material source', short: 'Injector source', list: true, options: 're-opt-components', icon: 'settings_input_component' },
    { key: 'indirect_source', label: 'Probable indirect material source', short: 'Indirect source', list: false, icon: 'account_tree' },
    { key: 'pump_source', label: 'Probable source from pump', short: 'Pump source', list: false, icon: 'water_pump' },
    { key: 'external_source', label: 'Probable external material source', short: 'External source', list: true, options: 're-opt-external', icon: 'output' },
    { key: 'remarks', label: 'Remarks', short: 'Remarks', list: false, multiline: true, icon: 'notes' },
  ];

  function escapeHtml(str) {
    return String(str === undefined || str === null ? '' : str)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  function clone(v) { return JSON.parse(JSON.stringify(v === undefined ? null : v)); }

  /** Editable state from the server form: values start as the form's starting values. */
  function initialState(form) {
    const particles = Array.isArray(form && form.particles) ? form.particles : [];
    return particles.map((p) => {
      const values = {};
      FIELDS.forEach((f) => {
        const fv = (p.fields || {})[f.key] || {};
        const v = fv.value;
        values[f.key] = f.list ? (Array.isArray(v) ? v.slice() : (v ? [String(v)] : [])) : (v === undefined || v === null ? '' : String(v));
      });
      return { key: p.key, label: p.label, decision: p.decision, inReportTable: !!p.inReportTable, fields: clone(p.fields || {}), values };
    });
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

  /** Value of a field as predicted (for "Use prediction"). */
  function predictedValue(particle, key) {
    const def = FIELDS.find((f) => f.key === key);
    const p = ((particle.fields || {})[key] || {}).predicted;
    if (def && def.list) return Array.isArray(p) ? p.slice() : (p ? [String(p)] : []);
    return p === undefined || p === null ? '' : String(p);
  }

  function hasValue(v) {
    return Array.isArray(v) ? v.length > 0 : String(v === undefined || v === null ? '' : v).trim() !== '';
  }

  /** Body of the download request. */
  function downloadPayload(analysisId, reviewer, state) {
    return {
      analysisId,
      reviewer: String(reviewer || '').trim(),
      particles: state.map((p) => ({ key: p.key, label: p.label, fields: clone(p.values) })),
    };
  }

  const api = { FIELDS, initialState, addItem, removeItem, moveItem, predictedValue, hasValue, downloadPayload, escapeHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ReportEditor = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

  const ORIGIN_BADGE = {
    report: ['from report', 'bg-slate-100 text-slate-600 border-slate-300'],
    prediction: ['predicted', 'bg-blue-50 text-blue-800 border-blue-200'],
    edited: ['edited', 'bg-amber-50 text-amber-800 border-amber-300'],
    empty: ['empty', 'bg-white text-slate-400 border-slate-200'],
  };

  let form = null;
  let state = [];
  let edited = {};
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
    el.className = `text-sm rounded-lg px-4 py-3 ${kind === 'error' ? 'bg-red-50 text-red-800 border border-red-200'
      : 'bg-emerald-50 text-emerald-800 border border-emerald-200'}`;
    el.classList.toggle('hidden', !msg);
  }

  function badge(origin) {
    const [text, cls] = ORIGIN_BADGE[origin] || ORIGIN_BADGE.empty;
    return `<span class="inline-flex items-center px-1.5 py-0.5 rounded border text-[10px] font-semibold uppercase tracking-wide ${cls}">${text}</span>`;
  }

  function originOf(pi, key) {
    if (edited[`${pi}:${key}`]) return 'edited';
    return ((state[pi].fields || {})[key] || {}).origin || 'empty';
  }

  function editedCount(pi) {
    return Object.keys(edited).filter((k) => k.startsWith(`${pi}:`)).length;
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
    return `<div class="flex flex-wrap gap-1.5">${items || '<span class="text-xs text-slate-400">Nothing selected yet.</span>'}</div>
      <div class="flex gap-1.5 mt-2">
        <input type="text" list="${f.options || ''}" class="flex-1 min-w-0 border border-slate-300 rounded-md px-2.5 py-1.5 text-xs focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none" placeholder="Type to add..." data-add-input="${pi}:${f.key}">
        <button type="button" class="btn-outline text-xs shrink-0" data-act="add" data-p="${pi}" data-f="${f.key}">
          <span class="material-symbols-outlined text-[15px]">add</span><span>Add</span>
        </button>
      </div>`;
  }

  function textInput(p, pi, f) {
    if (f.multiline) {
      return `<textarea rows="2" class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs w-full focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none" data-text="${pi}:${f.key}">${escapeHtml(p.values[f.key])}</textarea>`;
    }
    return `<input type="text" ${f.options ? `list="${f.options}"` : ''} class="border border-slate-300 rounded-md px-2.5 py-1.5 text-xs w-full focus:ring-2 focus:ring-[#ED0007] focus:border-[#ED0007] outline-none" value="${escapeHtml(p.values[f.key])}" data-text="${pi}:${f.key}">`;
  }

  function referencePanel(p, fv, pred) {
    const predText = Array.isArray(pred) ? pred.join(', ') : pred;
    const predHtml = hasValue(pred)
      ? `<div class="text-blue-800"><span class="font-semibold">Prediction:</span> ${escapeHtml(predText)}
          <button type="button" class="ml-1 underline font-semibold" data-act="use-pred" data-p="${p.i}" data-f="${p.f}">Use</button></div>`
      : '';
    const repHtml = fv.report
      ? `<div class="text-slate-600"><span class="font-semibold">In report:</span> ${escapeHtml(fv.report)}</div>`
      : '';
    if (!predHtml && !repHtml) return '';
    return `<div class="rounded-md bg-slate-50 border border-slate-200 px-2.5 py-2 text-[11px] leading-relaxed space-y-1">${repHtml}${predHtml}</div>`;
  }

  function fieldHtml(p, pi, f) {
    const fv = (p.fields || {})[f.key] || {};
    const origin = originOf(pi, f.key);
    const pred = predictedValue(p, f.key);
    const editor = f.list ? listChips(p, pi, f) : textInput(p, pi, f);
    return `<div class="grid lg:grid-cols-[minmax(0,1fr)_280px] gap-3 px-4 py-3 border-t border-slate-100" data-field="${f.key}">
      <div class="min-w-0">
        <div class="flex items-center gap-2 mb-1.5">
          <span class="material-symbols-outlined text-[16px] text-slate-400">${f.icon}</span>
          <span class="text-xs font-semibold text-slate-800">${escapeHtml(f.label)}</span>
          ${badge(origin)}
        </div>
        ${editor}
      </div>
      ${referencePanel({ i: pi, f: f.key }, fv, pred)}
    </div>`;
  }

  function particleCard(p, pi) {
    const ec = editedCount(pi);
    return `<section class="bg-white border border-slate-200 rounded-xl shadow-sm overflow-hidden" data-particle="${pi}" id="re-particle-${pi}">
      <header class="flex flex-wrap items-center gap-3 px-4 py-3 bg-slate-50 border-b border-slate-200 cursor-pointer"
              role="button" tabindex="0" aria-expanded="${collapsed[pi] ? 'false' : 'true'}" data-act="toggle" data-p="${pi}">
        <span class="material-symbols-outlined text-slate-400 text-[20px]">${collapsed[pi] ? 'chevron_right' : 'expand_more'}</span>
        <span class="text-sm font-bold text-slate-900">${escapeHtml(p.label || `Particle ${pi + 1}`)}</span>
        ${p.decision ? `<span class="text-[11px] text-slate-600 bg-white border border-slate-200 rounded-full px-2 py-0.5">${escapeHtml(p.decision)}</span>` : ''}
        <span class="text-[11px] ${p.inReportTable ? 'text-emerald-700' : 'text-amber-700'}">
          ${p.inReportTable ? 'fills its Particle Details table' : 'summary table at the end'}</span>
        ${ec ? `<span class="ml-auto text-[11px] font-semibold text-amber-800 bg-amber-50 border border-amber-200 rounded-full px-2 py-0.5">${ec} edited</span>` : ''}
      </header>
      <div class="${collapsed[pi] ? 'hidden' : ''}">${collapsed[pi] ? '' : FIELDS.map((f) => fieldHtml(p, pi, f)).join('')}</div>
    </section>`;
  }

  function matchesFilter(p, q) {
    if (!q) return true;
    const hay = [p.label, JSON.stringify(p.values), JSON.stringify(p.fields)].join(' ').toLowerCase();
    return hay.includes(q);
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
      nav.innerHTML = state.map((p, pi) => `<button type="button" data-jump="${pi}" class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-xs ${editedCount(pi) ? 'border-amber-300 bg-amber-50 text-amber-900' : 'border-slate-200 bg-white text-slate-700'} hover:border-[#ED0007]">
          <span class="font-semibold">${escapeHtml(p.label || `Particle ${pi + 1}`)}</span>
          ${editedCount(pi) ? '<span class="w-1.5 h-1.5 rounded-full bg-amber-500"></span>' : ''}
        </button>`).join('');
      nav.classList.toggle('hidden', state.length < 2);
    }
    const count = document.getElementById('re-edited-count');
    if (count) {
      const n = Object.keys(edited).length;
      count.textContent = n ? `${n} field${n > 1 ? 's' : ''} edited` : 'No edits yet';
      count.className = `text-xs font-semibold ${n ? 'text-amber-800' : 'text-slate-400'}`;
    }
    const dl = document.getElementById('re-download');
    if (dl) dl.disabled = !state.length;
  }

  function setValue(pi, key, value) {
    state[pi].values[key] = value;
    edited[`${pi}:${key}`] = true;
  }

  function onClick(ev) {
    const b = ev.target.closest('button[data-act], header[data-act]');
    if (!b) return;
    const act = b.dataset.act;
    if (act === 'toggle') {
      toggleParticle(Number(b.dataset.p));
      return;
    }
    const pi = Number(b.dataset.p);
    const key = b.dataset.f;
    const list = state[pi].values[key];
    const i = Number(b.dataset.i);
    if (act === 'remove') setValue(pi, key, removeItem(list, i));
    if (act === 'up') setValue(pi, key, moveItem(list, i, -1));
    if (act === 'down') setValue(pi, key, moveItem(list, i, 1));
    if (act === 'add') {
      const inp = document.querySelector(`[data-add-input="${pi}:${key}"]`);
      setValue(pi, key, addItem(list, inp ? inp.value : ''));
    }
    if (act === 'use-pred') setValue(pi, key, predictedValue(state[pi], key));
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

  function toggleParticle(pi) {
    collapsed[pi] = !collapsed[pi];
    render();
  }

  function onInput(ev) {
    const t = ev.target.dataset && ev.target.dataset.text;
    if (!t) return;
    const [pi, key] = t.split(':');
    state[Number(pi)].values[key] = ev.target.value;
    edited[`${pi}:${key}`] = true;
    const c = document.getElementById('re-edited-count');
    if (c) {
      const n = Object.keys(edited).length;
      c.textContent = `${n} field${n > 1 ? 's' : ''} edited`;
      c.className = 'text-xs font-semibold text-amber-800';
    }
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
    setValue(Number(pi), key, addItem(state[Number(pi)].values[key], ev.target.value));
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

  async function prefill(file) {
    const r = rootEl();
    const result = latestResult();
    const payload = { analysisId: result.analysisId, result };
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
    edited = {};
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
    status('Report downloaded.', 'ok');
  }

  document.addEventListener('DOMContentLoaded', () => {
    if (!rootEl()) return;
    const host = document.getElementById('re-particles');
    host.addEventListener('click', onClick);
    host.addEventListener('input', onInput);
    host.addEventListener('keydown', onKey);
    document.getElementById('re-tabs').addEventListener('click', onNav);
    document.getElementById('re-download').addEventListener('click', () => { download().catch((e) => status(String(e), 'error')); });
    document.getElementById('re-reset').addEventListener('click', () => {
      if (form) { state = initialState(form); edited = {}; collapsed = {}; render(); }
    });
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
