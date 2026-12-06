/** Ratio gate editor on the Knowledge Base page: row checks and the merge into the rule-set overrides. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const E = require('../../static/js/kb_ratio_editor.js');

const row = (over = {}) => ({ num: 'Cr', den: 'Ni', min: 1.4, max: 3.2, note: 'x', ...over });

test('valid rows pass', () => {
  assert.deepEqual(E.validateRows([row(), row({ num: 'Cr', den: 'Mn' })]), []);
  assert.deepEqual(E.validateRows([]), []);
});

test('each kind of mistake is reported on its row and field', () => {
  const find = (rows) => E.validateRows(rows).map((e) => `${e.row}.${e.field}`);
  assert.deepEqual(find([row({ num: 'Qq' })]), ['0.num']);
  assert.deepEqual(find([row({ den: 'Cr' })]), ['0.den']);
  assert.deepEqual(find([row({ min: 3, max: 1 })]), ['0.max']);
  assert.deepEqual(find([row({ min: '' })]), ['0.min']);
  assert.deepEqual(find([row({ max: 5000 })]), ['0.max']);
  assert.deepEqual(find([row({ note: '<b>' })]), ['0.note']);
  assert.deepEqual(find([row(), row()]), ['1.num']);
  assert.equal(E.validateRows(new Array(13).fill(0).map((_, i) => row({ num: E.SYMBOLS[i + 10] }))).some((e) => e.row === -1), true);
});

test('payload has numbers and trimmed text', () => {
  assert.deepEqual(E.toPayload([{ num: ' Cr ', den: 'Ni', min: '1.4', max: '3.2', note: ' why ' }]),
    [{ num: 'Cr', den: 'Ni', min: 1.4, max: 3.2, note: 'why' }]);
});

test('merging replaces only the ratios of the family and keeps every other override', () => {
  const overrides = { engine: 'combined', location_prior_weight: 0.4, families: { F4: { enabled: true, label: 'X' }, F1a: { enabled: false } } };
  const shipped = [row()];
  const merged = E.mergeOverrides(overrides, 'F4', [row({ min: 2 })], shipped);
  assert.deepEqual(merged.families.F4, { enabled: true, label: 'X', ratios: [row({ min: 2 })] });
  assert.equal(merged.engine, 'combined');
  assert.equal(merged.location_prior_weight, 0.4);
  assert.deepEqual(merged.families.F1a, { enabled: false });
  assert.deepEqual(overrides.families.F4, { enabled: true, label: 'X' }); // input untouched
});

test('going back to the shipped gates drops the override and empty entries', () => {
  const overrides = { families: { F4: { ratios: [row({ min: 2 })] } } };
  assert.deepEqual(E.mergeOverrides(overrides, 'F4', [row()], [row()]), {});
  const keep = { families: { F4: { ratios: [row({ min: 2 })], label: 'X' } } };
  assert.deepEqual(E.mergeOverrides(keep, 'F4', [row()], [row()]), { families: { F4: { label: 'X' } } });
});

test('removing every gate is a real override when the shipped family has gates', () => {
  assert.deepEqual(E.mergeOverrides({}, 'F4', [], [row()]), { families: { F4: { ratios: [] } } });
  assert.deepEqual(E.mergeOverrides({}, 'F4', [], []), {});
});

test('server error paths are placed on the row', () => {
  assert.deepEqual(E.locateError({ field: 'families.F4.ratios[2].min' }, 'F4'), { row: 2, field: 'min' });
  assert.deepEqual(E.locateError({ field: 'families.CRIN-F4.ratios[0]' }, 'CRIN-F4'), { row: 0, field: '' });
  assert.deepEqual(E.locateError({ field: 'families' }, 'F4'), { row: -1, field: '' });
  assert.deepEqual(E.locateError(null, 'F4'), { row: -1, field: '' });
});

test('text is escaped', () => {
  assert.equal(E.esc('<a href="x">&</a>'), '&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;');
});
