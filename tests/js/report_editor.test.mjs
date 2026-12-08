/** Report editor helpers: list edits, "use prediction", and the download payload. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const { loadPage } = require('./dom_stub.cjs');
const RE = require('../../static/js/report_editor.js');

const FORM = {
  particles: [{
    key: 1, label: 'Particle 1', decision: 'identified', inReportTable: true,
    fields: {
      chemistry: { value: '~1.5 Mn plain carbon steel', predicted: '~1.5 Mn plain carbon steel', report: '1.5 Mn Steel', original: '1.5 Mn Steel', origin: 'prediction' },
      injector_source: { value: ['Magnet Nut', 'NR Nut'], predicted: ['Magnet Nut', 'NR Nut'], report: 'DGV Bushing', original: 'DGV Bushing', origin: 'prediction' },
      external_source: { value: ['High Pressure Pipe (HPP)'], predicted: ['High Pressure Pipe (HPP)'], report: 'High Pressure Pipe (HPP)', original: 'High Pressure Pipe (HPP)', origin: 'report' },
      pump_source: { value: '??', predicted: '', report: '??', original: '??', origin: 'report' },
    },
  }],
};

test('predicted changes start applied; unchanged fields keep the report text', () => {
  const s = RE.initialState(FORM);
  assert.equal(s[0].values.chemistry, '~1.5 Mn plain carbon steel');
  assert.deepEqual(s[0].values.injector_source, ['Magnet Nut', 'NR Nut']);
  assert.equal(s[0].modes.chemistry, 'prediction');
  assert.equal(s[0].modes.external_source, 'original');
  assert.equal(s[0].values.pump_source, '??');
  assert.equal(RE.changeCount(s), 2);
  assert.equal(RE.fieldStatus(s[0], 'chemistry'), 'applied');
  assert.deepEqual(RE.initialState({}), []);
});

test('cancel restores the exact report text; apply all brings predictions back', () => {
  const s = RE.initialState(FORM);
  RE.setMode(s[0], 'chemistry', 'original');
  assert.equal(s[0].values.chemistry, '1.5 Mn Steel');
  assert.equal(RE.fieldStatus(s[0], 'chemistry'), 'cancelled');
  assert.equal(RE.changeCount(s), 1);
  RE.setAll(s, 'original');
  assert.equal(RE.changeCount(s), 0);
  assert.deepEqual(s[0].values.injector_source, ['DGV Bushing']);
  assert.equal(s[0].values.pump_source, '??');
  assert.equal(RE.hasChange(s[0], 'external_source'), false);
  RE.setAll(s, 'prediction');
  assert.equal(RE.changeCount(s), 2);
});

test('typing makes a field custom', () => {
  const s = RE.initialState(FORM);
  RE.setValue(s[0], 'pump_source', 'Pump A');
  assert.equal(s[0].modes.pump_source, 'custom');
  assert.equal(RE.fieldStatus(s[0], 'pump_source'), 'custom');
  assert.equal(RE.changeCount(s, 0), 3);
});
test('add, remove and move list items; duplicates ignored', () => {
  let l = RE.addItem(['A'], ' B ');
  l = RE.addItem(l, 'b');
  assert.deepEqual(l, ['A', 'B']);
  assert.deepEqual(RE.moveItem(l, 1, -1), ['B', 'A']);
  assert.deepEqual(RE.moveItem(l, 0, -1), ['A', 'B']);
  assert.deepEqual(RE.removeItem(l, 0), ['B']);
  assert.deepEqual(RE.addItem(l, '  '), ['A', 'B']);
});

test('download payload carries the values to write', () => {
  const s = RE.initialState(FORM);
  RE.setMode(s[0], 'chemistry', 'original');
  const body = RE.downloadPayload('hist-1', ' Asha ', s);
  assert.equal(body.analysisId, 'hist-1');
  assert.equal(body.reviewer, 'Asha');
  assert.deepEqual(body.particles[0].fields.injector_source, ['Magnet Nut', 'NR Nut']);
  assert.equal(body.particles[0].fields.chemistry, '1.5 Mn Steel');
  assert.equal(body.particles[0].key, 1);
});
test('reorderItem moves an item to a new place', () => {
  assert.deepEqual(RE.reorderItem(['A', 'B', 'C'], 0, 2), ['B', 'C', 'A']);
  assert.deepEqual(RE.reorderItem(['A', 'B', 'C'], 2, 0), ['C', 'A', 'B']);
  assert.deepEqual(RE.reorderItem(['A', 'B'], 1, 5), ['A', 'B']);
});

const CANDS = [{ name: 'Magnet Nut', pct: 45 }, { name: 'NR Nut', pct: 30 }, { name: 'Edge Filter', pct: 12 },
  { name: 'Nozzle Nut', pct: 8 }, { name: 'DGV Bushing', pct: 5 }];
const FORM_C = {
  particles: [{
    key: 1, label: 'Particle 1', decision: 'identified', inReportTable: true,
    fields: {
      injector_source: { value: ['Magnet Nut', 'NR Nut', 'Edge Filter'], predicted: ['Magnet Nut', 'NR Nut', 'Edge Filter'],
        report: 'DGV Bushing', original: 'DGV Bushing', origin: 'prediction', candidates: CANDS },
    },
  }],
};

test('candidates: best 3 start ticked; a 4th can be ticked and unticked again', () => {
  const s = RE.initialState(FORM_C);
  const p = s[0];
  assert.equal(RE.candidatesOf(p, 'injector_source').length, 5);
  assert.deepEqual(CANDS.map((c) => RE.isPicked(p, 'injector_source', c.name)), [true, true, true, false, false]);
  RE.togglePick(p, 'injector_source', 'Nozzle Nut');
  assert.deepEqual(p.values.injector_source, ['Magnet Nut', 'NR Nut', 'Edge Filter', 'Nozzle Nut']);
  assert.equal(RE.fieldStatus(p, 'injector_source'), 'custom');
  RE.togglePick(p, 'injector_source', 'Nozzle Nut');
  assert.deepEqual(p.values.injector_source, ['Magnet Nut', 'NR Nut', 'Edge Filter']);
  assert.equal(RE.fieldStatus(p, 'injector_source'), 'applied');
  RE.togglePick(p, 'injector_source', 'NR Nut');
  assert.deepEqual(p.values.injector_source, ['Magnet Nut', 'Edge Filter']);
  assert.deepEqual(RE.downloadPayload('x', '', s).particles[0].fields.injector_source, ['Magnet Nut', 'Edge Filter']);
  assert.deepEqual(RE.candidatesOf({ fields: {} }, 'injector_source'), []);
});

test('editor lists every candidate with its score, ticked ones checked', async () => {
  const page = await renderPage({ analysisId: 'hist-2', filename: 'r.docx', options: {}, particles: FORM_C.particles });
  const html = page.dom.byId.get('re-particles').innerHTML;
  assert.match(html, /Predicted candidates \(5\)/);
  assert.equal((html.match(/data-act="pick"/g) || []).length, 5);
  assert.equal((html.match(/role="checkbox" aria-checked="true"/g) || []).length, 3);
  assert.match(html, /Nozzle Nut<\/span><small[^>]*>8%<\/small>/);
  const share = { ...FORM_C.particles[0], fields: { injector_source: { ...FORM_C.particles[0].fields.injector_source,
    candidates: [{ name: 'Magnet Nut', pct: 35, kind: 'share' }] } } };
  const page2 = await renderPage({ analysisId: 'hist-3', filename: 'r.docx', options: {}, particles: [share] });
  assert.match(page2.dom.byId.get('re-particles').innerHTML, />35% share<\/small>/);
  assert.deepEqual(page.errors, []);
});

test('reviewer quick picks add and remove names in the Reviewed by text', () => {
  let v = RE.toggleReviewer('', 'Jaywant Nagrale');
  assert.equal(v, 'Jaywant Nagrale');
  v = RE.toggleReviewer(v, 'Amit Darade');
  assert.equal(v, 'Jaywant Nagrale, Amit Darade');
  assert.equal(RE.toggleReviewer(v, 'jaywant  nagrale'), 'Amit Darade');
  assert.equal(RE.toggleReviewer('Asha and Amit Darade', 'Amit Darade'), 'Asha');
  assert.deepEqual(RE.reviewerNames(' A ,B '), ['A', 'B']);
});

test('escapeHtml escapes markup', () => {
  assert.equal(RE.escapeHtml('<b>"x"</b>'), '&lt;b&gt;&quot;x&quot;&lt;/b&gt;');
});

const FORM2 = {
  analysisId: 'hist-1', filename: 'r.docx', options: {},
  particles: [
    { key: 1, label: 'Particle 1', decision: 'ambiguous', inReportTable: true, fields: {
      chemistry: { value: '1.5 Mn Steel', predicted: '~1.5 Mn plain carbon steel', report: '1.5 Mn Steel', original: '1.5 Mn Steel', origin: 'prediction' },
      injector_source: { value: ['DGV Bushing'], predicted: ['Magnet Nut'], report: 'DGV Bushing', original: 'DGV Bushing', origin: 'prediction' },
      external_source: { value: ['High Pressure Pipe (HPP)'], predicted: ['High Pressure Pipe (HPP)'], report: '', original: '', origin: 'prediction' } } },
    { key: null, label: 'Particle 2', decision: 'identified', inReportTable: false, fields: {
      chemistry: { value: 'Iron', predicted: 'Iron', report: '', original: '', origin: 'prediction' } } },
  ],
};

async function renderPage(form) {
  const page = loadPage(['static/js/report_editor.js'], {
    session: { DHATU_LATEST_PREDICTION: JSON.stringify({ analysisId: form.analysisId }) },
    fetchImpl: async () => ({ ok: true, json: async () => JSON.parse(JSON.stringify(form)) }),
  });
  page.dom.document.getElementById('report-editor-root').dataset.storageKey = 'DHATU_LATEST_PREDICTION';
  page.fire('DOMContentLoaded');
  await new Promise((resolve) => setTimeout(resolve, 20));
  return page;
}

test('editor renders a card per particle with origin badges and a reference panel', async () => {
  const page = await renderPage(FORM2);
  const html = page.dom.byId.get('re-particles').innerHTML;
  assert.match(html, /Particle 1/);
  assert.match(html, /Apply/);
  assert.match(html, /role=\"switch\"/);
  assert.match(html, /Original report/);
  assert.match(html, /Report output/);
  assert.match(html, /1 change selected|\d+ changes selected/);
  assert.match(html, /fills its Particle Details table/);
  assert.match(html, /summary table at the end/);
  assert.match(page.dom.byId.get('re-changes-count').textContent, /\d+ changes? will be written/);
  const tabs = page.dom.byId.get('re-tabs').innerHTML;
  assert.match(tabs, /Particle 2/);
  assert.deepEqual(page.errors, []);
});

test('single particle hides the particle navigator', async () => {
  const one = { ...FORM2, particles: [FORM2.particles[0]] };
  const page = await renderPage(one);
  assert.equal(page.dom.byId.get('re-tabs').classList.contains('hidden'), true);
});
