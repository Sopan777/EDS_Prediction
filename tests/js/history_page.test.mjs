/** History page: the saved-runs filter. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const H = require('../../static/js/history_page.js');

const run = { family: '~1.5 Mn plain carbon steel', source: '0Km CRI.I. 26-189 Particle In IC Stud (TML) .....08.docx', id: 'hist-1796579859830-f8f0d4', decision: 'identified' };

test('an empty filter matches every run', () => {
  assert.equal(H.matchesRun(run, ''), true);
  assert.equal(H.matchesRun(run, '   '), true);
  assert.equal(H.matchesRun(run, undefined), true);
});

test('the filter looks at family, file name, id and status, ignoring case', () => {
  assert.equal(H.matchesRun(run, 'PLAIN carbon'), true);
  assert.equal(H.matchesRun(run, 'ic stud'), true);
  assert.equal(H.matchesRun(run, 'f8f0d4'), true);
  assert.equal(H.matchesRun(run, 'Identified'), true);
  assert.equal(H.matchesRun(run, 'nothing here'), false);
});

test('missing values do not break the filter', () => {
  assert.equal(H.matchesRun({}, 'abc'), false);
  assert.equal(H.matchesRun(null, ''), true);
});
