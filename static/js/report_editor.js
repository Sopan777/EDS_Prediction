/**
 * static/js/report_editor.js
 * ==========================
 * Report editor page (templates/analyzer/report_editor.html), CRI and CRIN.
 *
 * Loads the latest prediction from sessionStorage, asks the server for the editor form
 * (predicted value, report value and starting value per field and particle), lets the user
 * edit it, and downloads the Word report with the values written in.
 *
 * Pure helpers (state handling, payload building) are exported under Node for
 * tests/js/report_editor.test.mjs; the DOM code runs only in the browser.
 */
(function (root) {
  'use strict';

  const FIELDS = [
    { key: 'chemistry', label: 'Chemistry', list: false, options: 're-opt-families' },
    { key: 'surface_coating', label: 'Surface coating', list: false },
    { key: 'injector_source', label: 'Probable injector material source', list: true, options: 're-opt-components' },
    { key: 'indirect_source', label: 'Probable indirect material source', list: false },
    { key: 'pump_source', label: 'Probable source from pump', list: false },
    { key: 'external_source', label: 'Probable external material source', list: true, options: 're-opt-external' },
    { key: 'remarks', label: 'Remarks', list: false, multiline: true },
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

  /** Body of the download request. */
  function downloadPayload(analysisId, reviewer, state) {
    return {
      analysisId,
      reviewer: String(reviewer || '').trim(),
      particles: state.map((p) => ({ key: p.key, label: p.label, fields: clone(p.values) })),
    };
  }

  const api = { FIELDS, initialState, addItem, removeItem, moveItem, predictedValue, downloadPayload, escapeHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ReportEditor = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

  const ORIGIN_BADGE = {
    report: ['from report', 'bg-slate-100 text-slate-700 border-slate-300'],
    prediction: ['predicted', 'bg-blue-50 text-blue-800 border-blue-200'],
    edited: ['edited', 'bg-amber-50 text-amber-800 border-amber-200'],
    empty: ['empty', 'bg-white text-slate-400 border-slate-200'],
  };

  let form = null;
  let state = [];
  let edited = {};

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
    return `<span class="px-1.5 py-0.5 rounded border text-[10px] font-semibold uppercase ${cls}">${text}</span>`;
  }

  function originOf(pi, key) {
    if (edited[`${pi}:${key}`]) return 'edited';
    return ((state[pi].fields || {})[key] || {}).origin || 'empty';
  }

  function fieldHtml(p, pi, f) {
    const fv = (p.fields || {})[f.key] || {};
    const reportText = fv.report ? `<div class="text-[11px] text-slate-500 mt-0.5">In report: ${escapeHtml(fv.report)}</div>` : '';
    const pred = predictedValue(p, f.key);
    const predText = (Array.isArray(pred) ? pred.length : pred)
      ? `<div class="text-[11px] text-blue-700 mt-0.5">Predicted: ${escapeHtml(Array.isArray(pred) ? pred.join(', ') : pred)}
         <button type="button" class="underline ml-1" data-act="use-pred" data-p="${pi}" data-f="${f.key}">use prediction</button></div>`
      : '';
    let input;
    if (f.list) {
      const items = p.values[f.key].map((v, i) => `<li class="flex items-center gap-1 bg-slate-50 border border-slate-200 rounded px-2 py-0.5">
          <span class="text-slate-400 text-[10px]">${i + 1}.</span><span>${escapeHtml(v)}</span>
          <button type="button" title="Move up" data-act="up" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="text-slate-500">&#9650;</button>
          <button type="button" title="Move down" data-act="down" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="text-slate-500">&#9660;</button>
          <button type="button" title="Remove" data-act="remove" data-p="${pi}" data-f="${f.key}" data-i="${i}" class="text-red-600 font-bold">&times;</button>
        </li>`).join('');
      input = `<ul class="flex flex-wrap gap-1 text-xs">${items || '<li class="text-slate-400">none</li>'}</ul>
        <div class="flex gap-1 mt-1">
          <input type="text" list="${f.options || ''}" class="border border-slate-300 rounded px-2 py-1 text-xs w-64" placeholder="Add..." data-add-input="${pi}:${f.key}">
          <button type="button" class="btn-outline text-xs" data-act="add" data-p="${pi}" data-f="${f.key}">Add</button>
        </div>`;
    } else if (f.multiline) {
      input = `<textarea rows="2" class="border border-slate-300 rounded px-2 py-1 text-xs w-full" data-text="${pi}:${f.key}">${escapeHtml(p.values[f.key])}</textarea>`;
    } else {
      input = `<input type="text" ${f.options ? `list="${f.options}"` : ''} class="border border-slate-300 rounded px-2 py-1 text-xs w-full" value="${escapeHtml(p.values[f.key])}" data-text="${pi}:${f.key}">`;
    }
    return `<div class="grid md:grid-cols-[220px_1fr] gap-2 py-2 border-t border-slate-100">
      <div class="text-xs font-semibold text-slate-700">${escapeHtml(f.label)} ${badge(originOf(pi, f.key))}</div>
      <div>${input}${reportText}${predText}</div></div>`;
  }

  function render() {
    const host = document.getElementById('re-particles');
    if (!host) return;
    host.innerHTML = state.map((p, pi) => `<section class="bg-white border border-slate-200 rounded-lg p-4" data-particle="${pi}">
        <div class="flex flex-wrap items-center gap-3">
          <h2 class="text-sm font-bold text-slate-900">${escapeHtml(p.label || `Particle ${pi + 1}`)}</h2>
          ${p.decision ? `<span class="text-[11px] text-slate-500">prediction: ${escapeHtml(p.decision)}</span>` : ''}
          <span class="text-[11px] ${p.inReportTable ? 'text-emerald-700' : 'text-amber-700'}">
            ${p.inReportTable ? 'written into its Particle Details table' : 'listed in the summary table at the end'}</span>
        </div>
        ${FIELDS.map((f) => fieldHtml(p, pi, f)).join('')}
      </section>`).join('') || '<p class="text-sm text-slate-500">No particles found in this report.</p>';
    const dl = document.getElementById('re-download');
    if (dl) dl.disabled = !state.length;
  }

  function setValue(pi, key, value) {
    state[pi].values[key] = value;
    edited[`${pi}:${key}`] = true;
  }

  function onClick(ev) {
    const b = ev.target.closest('button[data-act]');
    if (!b) return;
    const pi = Number(b.dataset.p);
    const key = b.dataset.f;
    const list = state[pi].values[key];
    const i = Number(b.dataset.i);
    if (b.dataset.act === 'remove') setValue(pi, key, removeItem(list, i));
    if (b.dataset.act === 'up') setValue(pi, key, moveItem(list, i, -1));
    if (b.dataset.act === 'down') setValue(pi, key, moveItem(list, i, 1));
    if (b.dataset.act === 'add') {
      const inp = document.querySelector(`[data-add-input="${pi}:${key}"]`);
      setValue(pi, key, addItem(list, inp ? inp.value : ''));
    }
    if (b.dataset.act === 'use-pred') setValue(pi, key, predictedValue(state[pi], key));
    render();
  }

  function onInput(ev) {
    const t = ev.target.dataset && ev.target.dataset.text;
    if (!t) return;
    const [pi, key] = t.split(':');
    state[Number(pi)].values[key] = ev.target.value;
    edited[`${pi}:${key}`] = true;
  }

  function onKey(ev) {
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
    fillOptions(form.options || {});
    const f = document.getElementById('re-file');
    if (f) f.textContent = `Report: ${form.filename}`;
    const rw = document.getElementById('re-reviewer-wrap');
    if (rw && form.reviewerFromSignIn) rw.classList.add('hidden');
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
    document.getElementById('re-download').addEventListener('click', () => { download().catch((e) => status(String(e), 'error')); });
    document.getElementById('re-reset').addEventListener('click', () => { if (form) { state = initialState(form); edited = {}; render(); } });
    const up = document.getElementById('re-upload-file');
    if (up) up.addEventListener('change', () => { if (up.files[0]) prefill(up.files[0]).catch((e) => status(String(e), 'error')); });
    if (!latestResult().analysisId) {
      status('No prediction found. Upload and predict a Word report first.', 'error');
      return;
    }
    prefill().catch((e) => status(String(e), 'error'));
  });
})(typeof window !== 'undefined' ? window : globalThis);
