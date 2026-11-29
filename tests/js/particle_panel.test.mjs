/** Property 6: the particle panel never throws and shows "not available" for missing values. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';

const require = createRequire(import.meta.url);
const { renderParticlePanelHtml, notAvailable } = require('../../static/js/particle_panel.js');
const { loadPage, ROOT } = require('./dom_stub.cjs');

function rng(seed) { let s = seed; return () => { s = (s * 1664525 + 1013904223) % 4294967296; return s / 4294967296; }; }

const WRONG = [undefined, null, '', [], {}, NaN, 0, 'text', 42, true, '<script>x</script>', [1, 2], { a: 1 }];

function full() {
  return {
    predictionModel: 'historic_particle_model',
    predictionEngine: { id: 'combined', label: 'Historic particle model with rule-engine fallback' },
    ruleSet: { version: 3, isDefault: false },
    particleCount: 1,
    particles: [{
      siteName: 'Site 1', spectrumIndices: [1, 2], decision: 'identified', reason: 'clear', materialFamily: 'Cr-Mn',
      familyCode: 'CRIN-F4', gradeHint: '16MnCr5', confidencePct: 82, isExternal: false,
      alternatives: [{ label: 'Free-cutting', probability: 0.12 }], historicParticles: 183, medianMetalBasis: { Fe: 97.1 },
      candidateComponents: [{ name: 'Injector Body', component_id: 'INJECTOR_BODY', compatibilityPct: 61, notes: 'historic analyst reports', basis: 'historic analyst reports' }],
    }],
    ruleEngine: { decision: 'ambiguous', materialFamily: 'Cr-Mn', familyCode: 'CRIN-F4', primary_component: 'Magnet Sleeve', candidateComponents: [] },
  };
}

function mutate(o, r) {
  if (Array.isArray(o)) return o.map((v) => (r() < 0.2 ? WRONG[Math.floor(r() * WRONG.length)] : mutate(v, r)));
  if (o && typeof o === 'object') {
    const out = {};
    for (const [k, v] of Object.entries(o)) {
      if (r() < 0.2) { if (r() < 0.5) out[k] = WRONG[Math.floor(r() * WRONG.length)]; } else out[k] = mutate(v, r);
    }
    return out;
  }
  return o;
}

test('full payload renders every field', () => {
  const html = renderParticlePanelHtml(full());
  for (const s of ['historic analyst reports', 'historic_particle_model', 'Injector Body', '16MnCr5', 'Magnet Sleeve', 'Rule set version']) {
    assert.ok(html.includes(s), s);
  }
});

test('notAvailable for every empty kind', () => {
  for (const v of [undefined, null, '', [], {}, NaN]) assert.equal(notAvailable(v), 'not available');
  assert.equal(notAvailable(0), '0');
});

test('escapes markup', () => {
  const p = full();
  p.particles[0].materialFamily = '<img src=x onerror=alert(1)>';
  const html = renderParticlePanelHtml(p);
  assert.ok(!html.includes('<img'));
  assert.ok(html.includes('&lt;img'));
});

test('non-array candidateComponents is treated as empty', () => {
  const p = full();
  p.particles[0].candidateComponents = 'oops';
  assert.ok(renderParticlePanelHtml(p).includes('not available'));
});

test('Property 6: random partial / wrong-type payloads never throw, missing leaves say "not available"', () => {
  const r = rng(7);
  for (let i = 0; i < 500; i += 1) {
    const p = mutate(full(), r);
    let html;
    assert.doesNotThrow(() => { html = renderParticlePanelHtml(p); });
    assert.equal(typeof html, 'string');
  }
  for (const v of WRONG) assert.doesNotThrow(() => renderParticlePanelHtml(v));
  const html = renderParticlePanelHtml({ particles: [{}] });
  assert.ok((html.match(/not available/g) || []).length >= 8);
});

test('CRI historicParticle block renders', () => {
  const html = renderParticlePanelHtml({ historicParticle: { decision: 'identified', familyCode: 'F1a', materialFamily: 'Plain carbon', confidencePct: 80,
    candidateComponents: [{ name: 'CRI Injector Body', share: 0.4, notes: 'historic analyst reports + fingerprint' }] }, perSpectrum: [{}] });
  assert.ok(html.includes('CRI Injector Body') && html.includes('historic analyst reports + fingerprint'));
});

test('every static/js file parses', async () => {
  const { execFileSync } = await import('node:child_process');
  for (const f of fs.readdirSync(path.join(ROOT, 'static/js')).filter((n) => n.endsWith('.js'))) {
    assert.doesNotThrow(() => execFileSync(process.execPath, ['--check', path.join(ROOT, 'static/js', f)]), f);
  }
});

test('results page: malformed payload does not blank the page', () => {
  const bad = { perSpectrum: [{ composition: { Fe: 99 }, decision: 'identified' }], particles: 'x', ruleEngine: 5 };
  const page = loadPage(['static/js/particle_panel.js', 'static/js/results.js'], {
    globals: { INITIAL_PREDICTION_DATA: bad, FORCE_SERVER_PREDICTION: true },
  });
  page.fire('DOMContentLoaded');
  assert.deepEqual(page.errors.filter(([k]) => k === 'listener'), []);
});
