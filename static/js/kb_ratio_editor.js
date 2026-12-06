/**
 * static/js/kb_ratio_editor.js
 * ============================
 * Edit the ratio gates of a material family on the Knowledge Base page (CRI and CRIN).
 *
 * The gates are part of the rule set: saving writes a new rule-set version through the rules API
 * (/api/rules/settings or /api/crin/rules/settings), keeps every other override, and the rule engine
 * uses the new gates from then on. "Restore shipped gates" goes back to the gates of the knowledge
 * file. Pure helpers are exported under Node for tests/js/kb_ratio_editor.test.mjs.
 */
(function (root) {
  'use strict';

  const SYMBOLS = ('H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc '
    + 'Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn '
    + 'Fr Ra Ac Th Pa U').split(' ');
  const MAX_RATIOS = 12;
  const MAX_NOTE = 300;

  function esc(v) {
    return String(v === undefined || v === null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;')
      .replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  }

  /** The rows of the editor as the rule-set list [{num, den, min, max, note}]. */
  function toPayload(rows) {
    return (rows || []).map((r) => ({
      num: String(r.num || '').trim(), den: String(r.den || '').trim(),
      min: Number(r.min), max: Number(r.max), note: String(r.note || '').trim(),
    }));
  }

  /** Quick checks before the request; the server checks again. Returns [{row, field, message}]. */
  function validateRows(rows) {
    const errs = [];
    const seen = new Set();
    const list = rows || [];
    if (list.length > MAX_RATIOS) errs.push({ row: -1, field: 'rows', message: `At most ${MAX_RATIOS} ratio gates per family.` });
    list.forEach((r, i) => {
      const num = String(r.num || '').trim();
      const den = String(r.den || '').trim();
      if (!SYMBOLS.includes(num)) errs.push({ row: i, field: 'num', message: `"${num}" is not an element symbol.` });
      if (!SYMBOLS.includes(den)) errs.push({ row: i, field: 'den', message: `"${den}" is not an element symbol.` });
      if (num && num === den) errs.push({ row: i, field: 'den', message: 'Numerator and denominator must differ.' });
      const lo = Number(r.min);
      const hi = Number(r.max);
      if (r.min === '' || r.min === null || !Number.isFinite(lo) || lo < 0 || lo > 1000) errs.push({ row: i, field: 'min', message: 'Min must be a number from 0 to 1000.' });
      if (r.max === '' || r.max === null || !Number.isFinite(hi) || hi < 0 || hi > 1000) errs.push({ row: i, field: 'max', message: 'Max must be a number from 0 to 1000.' });
      if (Number.isFinite(lo) && Number.isFinite(hi) && lo > hi) errs.push({ row: i, field: 'max', message: 'Min is greater than max.' });
      if (/[<>]/.test(String(r.note || '')) || String(r.note || '').length > MAX_NOTE) errs.push({ row: i, field: 'note', message: `Note: text up to ${MAX_NOTE} characters, without < or >.` });
      if (SYMBOLS.includes(num) && SYMBOLS.includes(den) && num !== den) {
        const key = `${num}/${den}`;
        if (seen.has(key)) errs.push({ row: i, field: 'num', message: `${key} is listed twice.` });
        seen.add(key);
      }
    });
    return errs;
  }

  const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

  /**
   * The overrides document with the ratios of one family replaced. Everything else is kept.
   * When the ratios equal the shipped ones the override is dropped (and an empty family entry with it).
   */
  function mergeOverrides(overrides, fid, ratios, shipped) {
    const out = JSON.parse(JSON.stringify(overrides || {}));
    out.families = out.families || {};
    const spec = out.families[fid] || {};
    const norm = (list) => (list || []).map((r) => ({ num: r.num, den: r.den, min: Number(r.min), max: Number(r.max), note: r.note || '' }));
    if (same(norm(ratios), norm(shipped))) delete spec.ratios; else spec.ratios = ratios;
    if (Object.keys(spec).length) out.families[fid] = spec; else delete out.families[fid];
    if (!Object.keys(out.families).length) delete out.families;
    return out;
  }

  /** Server error "families.F4.ratios[1].min" -> {row: 1, field: 'min'}; other paths -> row -1. */
  function locateError(err, fid) {
    const m = new RegExp(`^families\\.${String(fid).replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\.ratios\\[(\\d+)\\](?:\\.(\\w+))?$`).exec(err && err.field || '');
    return m ? { row: Number(m[1]), field: m[2] || '' } : { row: -1, field: '' };
  }

  const api = { SYMBOLS, MAX_RATIOS, toPayload, validateRows, mergeOverrides, locateError, esc };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.KbRatioEditor = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

  const $ = (id) => document.getElementById(id);
  let rows = [];
  let shipped = [];
  let overrides = {};
  let busy = false;

  function csrf() {
    const m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  }

  function host() { return $('gate-editor'); }
  function cfg() {
    const b = $('btn-edit-gates');
    return b ? { fid: b.dataset.fid, url: b.dataset.api, ret: b.dataset.return } : null;
  }

  function rowHtml(r, i) {
    const inp = 'border border-slate-300 rounded-md px-2 py-1.5 text-xs bg-white focus:outline-none focus:border-slate-600';
    return `<tr data-row="${i}">
      <td class="py-1.5 pr-1"><input class="${inp} w-16 font-mono-code" list="kb-elements" data-f="num" value="${esc(r.num)}" aria-label="Numerator element"></td>
      <td class="py-1.5 px-1 text-slate-400 font-bold">/</td>
      <td class="py-1.5 pr-3"><input class="${inp} w-16 font-mono-code" list="kb-elements" data-f="den" value="${esc(r.den)}" aria-label="Denominator element"></td>
      <td class="py-1.5 pr-3"><input class="${inp} w-20 font-mono-code" type="number" step="0.01" min="0" max="1000" data-f="min" value="${esc(r.min)}" aria-label="Minimum"></td>
      <td class="py-1.5 pr-3"><input class="${inp} w-20 font-mono-code" type="number" step="0.01" min="0" max="1000" data-f="max" value="${esc(r.max)}" aria-label="Maximum"></td>
      <td class="py-1.5 pr-3 w-full"><input class="${inp} w-full" maxlength="${MAX_NOTE}" data-f="note" value="${esc(r.note)}" placeholder="Why this band (optional)" aria-label="Rationale"></td>
      <td class="py-1.5"><button type="button" class="text-slate-400 hover:text-rose-600 text-lg leading-none px-1" data-act="remove" data-i="${i}" title="Remove this gate" aria-label="Remove gate ${i + 1}">&times;</button>
        <div class="text-[11px] text-rose-600" data-err="${i}"></div></td>
    </tr>`;
  }

  function render(message, kind) {
    const h = host();
    if (!h) return;
    const c = cfg();
    h.innerHTML = `<div class="rounded-lg border border-blue-200 bg-blue-50/40 p-4 space-y-3">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div>
          <div class="text-sm font-bold text-slate-900">Edit ratio gates of ${esc(c.fid)}</div>
          <p class="text-[11px] text-slate-600 mt-0.5">A measured ratio outside [min, max] contradicts the family in the rule engine. Saving creates a new rule-set version (Settings &gt; Prediction rules lists the versions).</p>
        </div>
        <button type="button" class="px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-50" data-act="restore">Restore shipped gates</button>
      </div>
      <div class="overflow-x-auto">
        <table class="text-xs"><thead><tr class="text-[10px] uppercase tracking-wider text-slate-500 text-left">
          <th colspan="3" class="pr-3 pb-1">Numerator / Denominator</th><th class="pr-3 pb-1">Min</th><th class="pr-3 pb-1">Max</th><th class="pb-1">Rationale</th><th></th></tr></thead>
          <tbody id="gate-rows">${rows.map(rowHtml).join('') || '<tr><td colspan="7" class="py-3 text-slate-500">No ratio gates. The family is judged by its element bands only.</td></tr>'}</tbody></table>
      </div>
      <datalist id="kb-elements">${SYMBOLS.map((s) => `<option value="${s}"></option>`).join('')}</datalist>
      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-50" data-act="add" ${rows.length >= MAX_RATIOS ? 'disabled' : ''}>+ Add ratio gate</button>
        <span class="flex-1"></span>
        <button type="button" class="px-3 py-1.5 text-xs font-semibold rounded-lg border border-slate-300 bg-white text-slate-700 hover:bg-slate-50" data-act="cancel">Cancel</button>
        <button type="button" class="px-4 py-1.5 text-xs font-bold rounded-lg bg-[#ED0007] text-white hover:bg-[#c90006] disabled:opacity-60" data-act="save" ${busy ? 'disabled' : ''}>${busy ? 'Saving...' : 'Save as new rule-set version'}</button>
      </div>
      <div id="gate-status" class="text-xs ${kind === 'error' ? 'text-rose-700' : 'text-slate-600'}" role="status">${message ? esc(message) : ''}</div>
    </div>`;
  }

  function readRows() {
    const out = [];
    document.querySelectorAll('#gate-rows tr[data-row]').forEach((tr) => {
      const r = {};
      tr.querySelectorAll('input[data-f]').forEach((i) => { r[i.dataset.f] = i.value; });
      out.push(r);
    });
    return out;
  }

  function showErrors(list) {
    document.querySelectorAll('[data-err]').forEach((e) => { e.textContent = ''; });
    document.querySelectorAll('#gate-rows input').forEach((i) => i.classList.remove('border-rose-500'));
    const general = [];
    list.forEach((e) => {
      if (e.row >= 0) {
        const cell = document.querySelector(`[data-err="${e.row}"]`);
        if (cell) cell.textContent = e.message;
        const inp = document.querySelector(`#gate-rows tr[data-row="${e.row}"] input[data-f="${e.field}"]`);
        if (inp) inp.classList.add('border-rose-500');
      } else {
        general.push(e.message);
      }
    });
    const s = $('gate-status');
    if (s && general.length) { s.textContent = general.join(' '); s.className = 'text-xs text-rose-700'; }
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

  async function open() {
    const c = cfg();
    const h = host();
    if (!c || !h) return;
    h.classList.remove('hidden');
    h.innerHTML = '<p class="text-xs text-slate-500">Loading the current gates...</p>';
    const r = await call(c.url, 'GET');
    if (!r.ok) {
      const why = r.status === 401 || r.status === 403 ? 'Your account is not allowed to change the rules.' : `Could not load the rule set (${r.status}).`;
      h.innerHTML = `<p class="text-xs text-rose-700">${why}</p>`;
      return;
    }
    overrides = r.data.overrides || {};
    const eff = ((r.data.effective || {}).families || {})[c.fid] || {};
    const def = ((r.data.defaults || {}).families || {})[c.fid] || {};
    rows = JSON.parse(JSON.stringify(eff.ratios || []));
    shipped = JSON.parse(JSON.stringify(def.ratios || []));
    render('');
    if (h.scrollIntoView) h.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }

  function close() {
    const h = host();
    if (h) { h.classList.add('hidden'); h.innerHTML = ''; }
    try { const u = new URL(location.href); u.searchParams.delete('edit'); history.replaceState(null, '', u); } catch (e) { /* ignore */ }
  }

  async function save() {
    const c = cfg();
    rows = readRows();
    const local = validateRows(rows);
    if (local.length) { render('Fix the highlighted values.', 'error'); showErrors(local); return; }
    busy = true;
    render('');
    const merged = mergeOverrides(overrides, c.fid, toPayload(rows), shipped);
    const r = await call(c.url, 'POST', { overrides: merged, name: `Ratio gates of ${c.fid}` });
    busy = false;
    if (r.ok) { location.href = c.ret || location.pathname; return; }
    const errs = (r.data.errors || []).map((e) => ({ ...locateError(e, c.fid), message: e.message || e.code }));
    const denied = r.status === 401 || r.status === 403;
    render(errs.length ? 'The rule set was not saved. See the messages.'
      : (denied ? 'Your account is not allowed to change the rules.' : (r.data.error || `The rule set was not saved (${r.status}).`)), 'error');
    showErrors(errs.length ? errs : []);
  }

  function onClick(ev) {
    const b = ev.target.closest('[data-act]');
    if (!b || !host() || !host().contains(b)) return;
    const act = b.dataset.act;
    if (act === 'add') { rows = readRows(); rows.push({ num: '', den: '', min: 0, max: 1, note: '' }); render(''); }
    if (act === 'remove') { rows = readRows(); rows.splice(Number(b.dataset.i), 1); render(''); }
    if (act === 'restore') { rows = JSON.parse(JSON.stringify(shipped)); render('Shipped gates restored. Save to use them.'); }
    if (act === 'cancel') close();
    if (act === 'save') save();
  }

  function wire() {
    const h = host();
    if (!h) return;
    h.addEventListener('click', onClick);
    document.querySelectorAll('[data-open-gate-editor]').forEach((b) => b.addEventListener('click', (e) => { e.preventDefault(); open(); }));
    if (new URLSearchParams(location.search).get('edit') === 'gates') open();
  }
  root.openRatioEditor = open;

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
  else wire();
})(typeof window !== 'undefined' ? window : globalThis);
