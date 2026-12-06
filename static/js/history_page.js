/**
 * static/js/history_page.js
 * =========================
 * History pages (CRI and CRIN): the saved-runs table, its filter, the three tabs, and loading a saved
 * run into the results view (results.js + results_workbench.js draw it).
 * matchesRun is exported under Node for tests/js/history_page.test.mjs.
 */
(function (root) {
  'use strict';

  /** Does a saved run (its data-* values) match the filter text? An empty filter matches everything. */
  function matchesRun(run, query) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return true;
    const r = run || {};
    return [r.family, r.source, r.id, r.decision].some((v) => String(v || '').toLowerCase().includes(q));
  }

  const api = { matchesRun };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.HistoryPage = api;
  if (typeof document === 'undefined') return;

  const $ = (id) => document.getElementById(id);
  const TABS = ['analyses', 'feedback', 'audit'];

  function switchHistoryTab(tab) {
    TABS.forEach((t) => {
      const view = $(`view-history-${t}`);
      const btn = $(`tab-btn-${t}`);
      if (view) view.classList.toggle('hidden', t !== tab);
      if (btn) btn.setAttribute('aria-selected', String(t === tab));
    });
  }
  root.switchHistoryTab = switchHistoryTab;

  function selectHistoryRunById(runId) {
    if (!runId || !Array.isArray(root.HISTORY_PAYLOADS)) return;
    const found = root.HISTORY_PAYLOADS.find((p) => p.analysisId === runId);
    if (!found) return;
    document.querySelectorAll('.analysis-row').forEach((row) => {
      row.classList.toggle('history-run-active', row.getAttribute('data-id') === runId);
    });
    reportPredictionState = found;
    openEditorIndices.clear();
    if (root.__wb) { root.__wb.selected = 0; root.__wb.query = ''; }
    const q = $('wb-search');
    if (q) q.value = '';
    saveStateToSessionStorage();
    renderAllResultsPage();
    switchHistoryTab('analyses');
  }
  root.selectHistoryRunById = selectHistoryRunById;

  function handleHistorySearch(query) {
    let shown = 0;
    document.querySelectorAll('.analysis-row').forEach((row) => {
      const ok = matchesRun({
        family: row.getAttribute('data-family'), source: row.getAttribute('data-source'),
        id: row.getAttribute('data-id'), decision: row.getAttribute('data-decision'),
      }, query);
      row.classList.toggle('hidden', !ok);
      if (ok) shown += 1;
    });
    const none = $('hr-no-match');
    if (none) none.classList.toggle('hidden', shown > 0 || !document.querySelector('.analysis-row'));
    const c = $('hr-visible-count');
    const total = document.querySelectorAll('.analysis-row').length;
    if (c) c.textContent = String(query || '').trim() ? `${shown} of ${total}` : `${total} saved`;
  }
  root.handleHistorySearch = handleHistorySearch;

  function toggleSavedRunsTable() {
    const panel = $('saved-runs-list-panel');
    const lbl = $('btn-toggle-runs-label');
    const btn = $('hr-toggle');
    if (!panel) return;
    const hidden = panel.classList.toggle('hidden');
    const count = document.querySelectorAll('.analysis-row').length;
    if (lbl) lbl.textContent = hidden ? `Show All Saved Runs (${count})` : `Hide Saved Runs Table (${count})`;
    if (btn) btn.setAttribute('aria-expanded', String(!hidden));
  }
  root.toggleSavedRunsTable = toggleSavedRunsTable;

  function wire() {
    document.querySelectorAll('[data-hist-tab]').forEach((b) => b.addEventListener('click', () => switchHistoryTab(b.dataset.histTab)));
    const body = $('analyses-table-body');
    if (body) {
      body.addEventListener('click', (ev) => {
        const row = ev.target.closest('.analysis-row');
        if (row) selectHistoryRunById(row.getAttribute('data-id'));
      });
      body.addEventListener('keydown', (ev) => {
        if (ev.key !== 'Enter' && ev.key !== ' ') return;
        const row = ev.target.closest('.analysis-row');
        if (row && ev.target === row) { ev.preventDefault(); selectHistoryRunById(row.getAttribute('data-id')); }
      });
    }
    const s = $('history-search-input');
    if (s) s.addEventListener('input', () => handleHistorySearch(s.value));
    const t = $('hr-toggle');
    if (t) t.addEventListener('click', toggleSavedRunsTable);
    const active = document.querySelector('.analysis-row.history-run-active');
    if (active && active.scrollIntoView) active.scrollIntoView({ block: 'nearest' });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
  else wire();
})(typeof window !== 'undefined' ? window : globalThis);
