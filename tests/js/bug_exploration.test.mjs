/**
 * tests/js/bug_exploration.test.mjs
 * =================================
 * Property 1 (Bug Condition) exploration tests for the browser scripts:
 * RESULT_RENDER (1.8) and the client-side half of PAGE_LOAD (1.9).
 * These FAIL on the unfixed code and must pass unchanged after the fix.
 *
 * Run: node --test tests/js
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';
import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const { loadPage, ROOT } = require('./dom_stub.cjs');

const CRIN_KEY = 'dhatu_bodh_crin_prediction_result';
const SHARED_KEY = 'DHATU_LATEST_PREDICTION';

function crinPayload() {
  const spectrum = {
    index: 1, spectrumIndex: 1, label: 'Spectrum 1', siteName: 'Site 1',
    composition: { Fe: 96.4, Cr: 1.1, Mn: 1.2, Si: 0.3 }, values: { Fe: 96.4, Cr: 1.1, Mn: 1.2, Si: 0.3 },
    decision: 'identified', family: 'Cr-Mn Case-Hardening Steel', familyCode: 'CRIN-F4',
    compatibility: 0.9, compatibilityPct: 90, candidateComponents: [], checks: [], caveats: [],
  };
  return {
    analysisId: 'crin-explore-marker-0001',
    decision: 'identified',
    materialFamily: 'Cr-Mn Case-Hardening Steel',
    familyCode: 'CRIN-F4',
    predictionModel: 'historic_particle_model',
    perSpectrum: [spectrum],
    allSpectra: [spectrum.composition],
    candidateComponents: [],
    particles: [{
      siteName: 'Site 1', spectrumIndices: [1], decision: 'identified', reason: 'clear winner',
      materialFamily: 'Cr-Mn Case-Hardening Steel', familyCode: 'CRIN-F4', gradeHint: '16MnCr5',
      confidencePct: 82, isExternal: false, alternatives: [],
      candidateComponents: [{ name: 'Injector Body', compatibilityPct: 61, notes: 'historic analyst reports', basis: 'historic' }],
      historicParticles: 183, medianMetalBasis: { Fe: 97.1, Cr: 1.1 },
    }],
    particleCount: 1,
    ruleEngine: { decision: 'ambiguous', materialFamily: 'Cr-Mn Case-Hardening Steel', familyCode: 'CRIN-F4', primary_component: 'RULE-ENGINE-MARKER-Magnet Sleeve', candidateComponents: [] },
  };
}

function resultsScripts() {
  const scripts = [];
  if (fs.existsSync(path.join(ROOT, 'static/js/particle_panel.js'))) scripts.push('static/js/particle_panel.js');
  scripts.push('static/js/results.js');
  return scripts;
}

test('RESULT_RENDER: CRIN particle payload is rendered on the results page', () => {
  const payload = crinPayload();
  const page = loadPage(resultsScripts(), {
    globals: {
      CRIN_MODE: true,
      STORAGE_PREDICTION_KEY: CRIN_KEY,
      INITIAL_PREDICTION_DATA: payload,
      FORCE_SERVER_PREDICTION: true,
      PREDICT_SPECTRUM_API_URL: '/api/crin/predict-spectrum',
    },
  });
  page.fire('DOMContentLoaded');
  const html = page.dom.writes.join('\n');
  const thrown = page.errors.filter(([kind]) => kind === 'listener');
  assert.deepEqual(thrown, [], 'results page threw while rendering');
  assert.ok(html.includes('historic analyst reports'), 'particle candidate notes are not rendered');
  assert.ok(html.includes('historic_particle_model'), 'predictionModel is not rendered');
  assert.ok(html.includes('RULE-ENGINE-MARKER'), 'ruleEngine block is not rendered');
});

test('PAGE_LOAD: a CRIN analysis does not appear on the CRI results page', async () => {
  const payload = crinPayload();
  // 1. Run the real CRIN analyzer flow (analyzer.js with the CRIN page globals).
  const analyzer = loadPage(['static/js/analyzer.js'], {
    globals: {
      ANALYZE_API_URL: '/api/crin/analyze',
      RESULTS_PAGE_URL: '/crin/results/',
      STORAGE_PREDICTION_KEY: CRIN_KEY,
      PRESETS_DATA: [],
      DATASET_ELEMENTS: [],
      getCSRFToken: () => '', // defined inline in templates/base.html
    },
    fetchImpl: async () => ({ ok: true, json: async () => payload }),
  });
  vm.runInContext("currentIngestMode = 'upload'; uploadedFileState = { name: 'crin.docx' };", analyzer.ctx);
  await analyzer.ctx.triggerPrediction(true);
  const stored = analyzer.sessionStorage._dump();
  assert.ok(stored[CRIN_KEY], 'CRIN analyzer did not store its result under the CRIN key');

  // 2. Open the CRI results page in the same browser tab (same sessionStorage contents).
  const cri = loadPage(resultsScripts(), { session: stored, globals: {} });
  cri.fire('DOMContentLoaded');
  const html = cri.dom.writes.join('\n');
  assert.ok(!html.includes('crin-explore-marker-0001') && !html.includes('Cr-Mn Case-Hardening Steel'),
    'the CRI results page shows the CRIN result (shared DHATU_LATEST_PREDICTION key)');
});

test('PAGE_LOAD: CRIN "Re-Predict All" posts to the CRIN analyze endpoint', async () => {
  const payload = crinPayload();
  const calls = [];
  const page = loadPage(resultsScripts(), {
    globals: {
      CRIN_MODE: true,
      STORAGE_PREDICTION_KEY: CRIN_KEY,
      ANALYZE_API_URL: '/api/crin/analyze',
      INITIAL_PREDICTION_DATA: payload,
      FORCE_SERVER_PREDICTION: true,
    },
    fetchImpl: async (url, opts) => { calls.push({ url, body: opts && opts.body }); return { ok: true, json: async () => payload }; },
  });
  page.fire('DOMContentLoaded');
  await page.ctx.repredictAllSpectra();
  assert.ok(calls.length > 0, 'repredictAllSpectra made no request');
  assert.equal(calls[0].url, '/api/crin/analyze');
});
