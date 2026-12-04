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
      chemistry: { value: '1.5 Mn Steel', predicted: '~1.5 Mn plain carbon steel', report: '1.5 Mn Steel', origin: 'report' },
      injector_source: { value: ['DGV Bushing'], predicted: ['Magnet Nut', 'NR Nut'], report: 'DGV Bushing', origin: 'report' },
      external_source: { value: ['High Pressure Pipe (HPP)'], predicted: ['High Pressure Pipe (HPP)'], report: '', origin: 'prediction' },
    },
  }],
};

test('initial state takes the starting values and fills every field', () => {
  const s = RE.initialState(FORM);
  assert.equal(s.length, 1);
  assert.equal(s[0].values.chemistry, '1.5 Mn Steel');
  assert.deepEqual(s[0].values.injector_source, ['DGV Bushing']);
  assert.deepEqual(s[0].values.pump_source, '');
  assert.deepEqual(s[0].values.external_source, ['High Pressure Pipe (HPP)']);
  assert.deepEqual(RE.initialState({}), []);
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

test('use prediction and the download payload', () => {
  const s = RE.initialState(FORM);
  s[0].values.injector_source = RE.predictedValue(s[0], 'injector_source');
  const body = RE.downloadPayload('hist-1', ' Asha ', s);
  assert.equal(body.analysisId, 'hist-1');
  assert.equal(body.reviewer, 'Asha');
  assert.deepEqual(body.particles[0].fields.injector_source, ['Magnet Nut', 'NR Nut']);
  assert.equal(body.particles[0].key, 1);
});

test('escapeHtml escapes markup', () => {
  assert.equal(RE.escapeHtml('<b>"x"</b>'), '&lt;b&gt;&quot;x&quot;&lt;/b&gt;');
});

const FORM2 = {
  analysisId: 'hist-1', filename: 'r.docx', options: {},
  particles: [
    { key: 1, label: 'Particle 1', decision: 'ambiguous', inReportTable: true, fields: {
      chemistry: { value: '1.5 Mn Steel', predicted: '~1.5 Mn plain carbon steel', report: '1.5 Mn Steel', origin: 'report' },
      injector_source: { value: ['DGV Bushing'], predicted: ['Magnet Nut'], report: 'DGV Bushing', origin: 'report' },
      external_source: { value: ['High Pressure Pipe (HPP)'], predicted: ['High Pressure Pipe (HPP)'], report: '', origin: 'prediction' } } },
    { key: null, label: 'Particle 2', decision: 'identified', inReportTable: false, fields: {
      chemistry: { value: 'Iron', predicted: 'Iron', report: '', origin: 'prediction' } } },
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
  assert.match(html, /from report/);
  assert.match(html, /predicted/);
  assert.match(html, /In report:/);
  assert.match(html, /Prediction:/);
  assert.match(html, /use prediction|Use/);
  assert.match(html, /fills its Particle Details table/);
  assert.match(html, /summary table at the end/);
  assert.match(page.dom.byId.get('re-edited-count').textContent, /No edits yet/);
  const tabs = page.dom.byId.get('re-tabs').innerHTML;
  assert.match(tabs, /Particle 2/);
  assert.deepEqual(page.errors, []);
});

test('single particle hides the particle navigator', async () => {
  const one = { ...FORM2, particles: [FORM2.particles[0]] };
  const page = await renderPage(one);
  assert.equal(page.dom.byId.get('re-tabs').classList.contains('hidden'), true);
});
