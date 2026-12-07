/** Prediction Rules editor (Knowledge Base, CRI and CRIN): override building, change counting, diff text. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const R = require('../../static/js/rules_editor.js');

const DEFAULTS = {
  engine: 'combined',
  families: {
    F4: { label: 'Stainless', enabled: true, element_bands: { Cr: { min: 14, max: 24, required: true } },
      ratios: [{ num: 'Cr', den: 'Ni', min: 1.4, max: 3.2, note: 'shipped' }], components: ['A', 'B'], low_prior_components: [] },
    F1: { label: 'Plain', enabled: true, element_bands: {}, ratios: [], components: [], low_prior_components: [] },
  },
  components: { A: { display_name: 'Alpha' }, B: { display_name: 'Beta' } },
  location_prior_weight: 0.5,
  abstention: { crin: { identified_min_p: 0.7 } },
};
const editOf = () => JSON.parse(JSON.stringify(DEFAULTS));

test('no edits: only the engine is sent', () => {
  assert.deepEqual(R.buildOverrides(editOf(), DEFAULTS), { engine: 'combined' });
});

test('each kind of edit becomes a sparse override', () => {
  const e = editOf();
  e.engine = 'rule_engine';
  e.families.F4.enabled = false;
  e.families.F4.label = '  Stainless 18/8 ';
  e.families.F4.element_bands.Cr.max = 30;
  e.families.F4.ratios.push({ num: ' Cr ', den: 'Mn', min: '0.5', max: 2, note: ' new ' });
  e.families.F4.components = ['B', 'A'];
  e.components.A.display_name = 'Alpha part';
  e.location_prior_weight = 0.8;
  e.abstention.crin.identified_min_p = 0.75;
  assert.deepEqual(R.buildOverrides(e, DEFAULTS), {
    engine: 'rule_engine',
    families: { F4: {
      enabled: false, label: 'Stainless 18/8', element_bands: { Cr: { min: 14, max: 30 } },
      ratios: [{ num: 'Cr', den: 'Ni', min: 1.4, max: 3.2, note: 'shipped' }, { num: 'Cr', den: 'Mn', min: 0.5, max: 2, note: 'new' }],
      components: ['B', 'A'], low_prior_components: [],
    } },
    components: { A: { display_name: 'Alpha part' } },
    location_prior_weight: 0.8,
    abstention: { crin: { identified_min_p: 0.75 } },
  });
});

test('a required flag change sends both bounds and the flag', () => {
  const e = editOf();
  e.families.F4.element_bands.Cr.required = false;
  assert.deepEqual(R.buildOverrides(e, DEFAULTS).families.F4.element_bands, { Cr: { min: 14, max: 24, required: false } });
});

test('removing every gate of a family is an override, restoring them is not', () => {
  const e = editOf();
  e.families.F4.ratios = [];
  assert.deepEqual(R.buildOverrides(e, DEFAULTS).families.F4, { ratios: [] });
  e.families.F4.ratios = [{ num: 'Cr', den: 'Ni', min: 1.4, max: 3.2, note: 'shipped' }];
  assert.equal(R.buildOverrides(e, DEFAULTS).families, undefined);
});

test('an empty gate value is passed on so the server can name the field', () => {
  const e = editOf();
  e.families.F1.ratios = [{ num: 'Cr', den: 'Ni', min: '', max: 2, note: '' }];
  assert.equal(R.buildOverrides(e, DEFAULTS).families.F1.ratios[0].min, '');
});

test('changes are counted against the saved rule set, not against the defaults', () => {
  const saved = { engine: 'combined', families: { F4: { label: 'X' } } };
  const e = editOf();
  e.families.F4.label = 'X';
  assert.equal(R.changeCount(R.buildOverrides(e, DEFAULTS), saved), 0);
  e.families.F4.label = 'Y';
  e.families.F1.enabled = false;
  assert.equal(R.changeCount(R.buildOverrides(e, DEFAULTS), saved), 2);
});

test('key order does not count as a change', () => {
  assert.equal(R.stable({ b: 1, a: { d: 2, c: [1, { y: 1, x: 2 }] } }), R.stable({ a: { c: [1, { x: 2, y: 1 }], d: 2 }, b: 1 }));
  assert.equal(R.changeCount({ a: 1, b: 2 }, { b: 2, a: 1 }), 0);
});

test('diff lines describe every override in plain words', () => {
  const e = editOf();
  e.engine = 'rule_engine';
  e.families.F4.enabled = false;
  e.families.F4.ratios = [];
  const lines = R.diffLines(R.buildOverrides(e, DEFAULTS), DEFAULTS, 'combined');
  assert.deepEqual(lines, ['Engine: combined -> rule_engine', 'F4: switched off', 'F4 ratio gates: none']);
});

test('text is escaped', () => {
  assert.equal(R.esc('<b a="1">&</b>'), '&lt;b a=&quot;1&quot;&gt;&amp;&lt;/b&gt;');
  assert.equal(R.SYMBOLS.includes('Fe') && R.SYMBOLS.includes('Ni') && !R.SYMBOLS.includes('Xx'), true);
});
