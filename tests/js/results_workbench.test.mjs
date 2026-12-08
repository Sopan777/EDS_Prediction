/** Results workbench: grouping, search, and the detail pane built from live result values. */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const W = require('../../static/js/results_workbench.js');

const spectrum = (n, particle, page, extra = {}) => ({
  label: `Particle #${particle} (Page ${page}) \u2014 Spectrum ${n}`, siteName: `Particle ${particle}`, page,
  decision: 'identified', family: '~1.5 Mn plain carbon steel', familyCode: 'F1b', compatibilityPct: 95,
  gradeHint: '16MnCr5-family / 1.5Mn steel', chemistryMeta: '1.5 Mn Steel', surfaceCoatingMeta: 'Nil',
  composition: { C: 8.63, Fe: 89.61 }, metalBasisComposition: { Fe: 98.07 }, alloyTotalPct: 91.37,
  candidateComponents: [
    { name: 'Magnet Nut', confidence: 86, fingerprintQuality: 'HIGH', sampleCount: 15, notes: 'compatible' },
    { name: 'NR Nut', compatibility: 0.71, fingerprintQuality: 'MEDIUM', sampleCount: 6 },
    { name: 'Bushing', confidence: 40 },
  ],
  indirectSourcePrediction: {
    decision: 'identified',
    topIndirectSource: { partName: 'Magnet Nut Spanner', location: 'Dis-Assembly Bench', material: 'CS', compatibilityPct: 86, withinToleranceElements: ['Mn'] },
    candidates: [{ partName: 'Magnet Nut Spanner', compatibilityPct: 86 }, { partName: 'IC Stud Tray', compatibilityPct: 70 }],
  },
  ...extra,
});

const SPECTRA = [spectrum(1, 1, 1), spectrum(2, 1, 1, { decision: 'ambiguous' }), spectrum(1, 2, 2, { family: 'Zn-phosphate coating' })];

test('labels are split into particle, page and spectrum', () => {
  const p = W.parseLabel(SPECTRA[0], 0);
  assert.equal(p.particleTitle, 'Particle 1 (Page 1)');
  assert.equal(p.title, 'Spectrum 1');
  assert.equal(p.particleNo, 1);
  const odd = W.parseLabel({ label: 'Some name', siteName: 'Site 1', page: 3 }, 4);
  assert.equal(odd.title, 'Some name');
  assert.match(odd.particleTitle, /Site 1 \(Page 3\)/);
});

test('spectra are grouped by particle and page in report order', () => {
  const g = W.groupSpectra(SPECTRA);
  assert.deepEqual(g.map((x) => x.title), ['Particle 1 (Page 1)', 'Particle 2 (Page 2)']);
  assert.deepEqual(g[0].items.map((i) => i.idx), [0, 1]);
  assert.deepEqual(W.groupSpectra(undefined), []);
});

test('search matches particle, family, component, station and element symbols', () => {
  const g = W.groupSpectra(SPECTRA);
  assert.equal(W.filterGroups(g, '').length, 2);
  assert.deepEqual(W.filterGroups(g, 'particle 2').map((x) => x.items.length), [1]);
  assert.equal(W.filterGroups(g, 'zn-phosphate')[0].items[0].idx, 2);
  assert.equal(W.filterGroups(g, 'spanner').reduce((n, x) => n + x.items.length, 0), 3);
  assert.deepEqual(W.filterGroups(g, 'nothing like this'), []);
});

test('status labels follow the existing pages', () => {
  assert.equal(W.statusInfo('identified').label, 'Identified');
  assert.equal(W.statusInfo('ambiguous').label, 'Candidate Pool');
  assert.equal(W.statusInfo('unknown').label, 'Needs Review');
  assert.equal(W.statusInfo(undefined).label, 'Needs Review');
});

test('list item subtitle: top component and short station name', () => {
  assert.equal(W.itemSubtitle(SPECTRA[0]), 'Magnet Nut \u00b7 Magnet Nut Spanner');
  assert.equal(W.shortStation('Station 11.1 (Pressing Unit & Seal Ring Socket)'), 'Station 11.1');
});

const ctx = { crin: false, editorOpen: false, supported: [{ symbol: 'Cu', name: 'Copper' }], indirectBox: () => '<div class="ind-box">box</div>' };

test('detail shows family, compatibility, grade, every alternative and the indirect source', () => {
  const html = W.buildDetailHtml(SPECTRA[0], 0, { particles: [] }, ctx);
  assert.match(html, /Particle 1 \u00b7 Spectrum 1/);
  assert.match(html, /F1b/);
  assert.match(html, /~1\.5 Mn plain carbon steel/);
  assert.match(html, /Compatibility: <strong>95%<\/strong> \u2022 Grade: 16MnCr5-family \/ 1\.5Mn steel/);
  assert.match(html, /Magnet Nut<\/span><span class="wb-tile-score">\(86%\)/);
  assert.match(html, /Also compatible: NR Nut, Bushing/);
  assert.match(html, /Report Chemistry: <strong>1\.5 Mn Steel<\/strong>/);
  assert.match(html, /Coating: <strong>Nil<\/strong>/);
  assert.match(html, /Magnet Nut Spanner/);
  assert.match(html, /Loc: Dis-Assembly Bench \u2022 In tol: Mn/);
  assert.match(html, /Also plausible: IC Stud Tray \(70%\)/);
  assert.match(html, /ind-box/);
});

test('Also compatible lists only the next two names, like the overview table', () => {
  const many = spectrum(1, 1, 1, {
    candidateComponents: ['A', 'B', 'C', 'D', 'E', 'F', 'G'].map((n, i) => ({ name: n, confidence: 90 - i * 10 })),
    indirectSourcePrediction: { decision: 'identified',
      topIndirectSource: { partName: 'P1', compatibilityPct: 80, material: 'CS' },
      candidates: ['P1', 'P2', 'P3', 'P4', 'P5'].map((n, i) => ({ partName: n, compatibilityPct: 80 - i * 5 })) },
  });
  const html = W.buildDetailHtml(many, 0, {}, ctx);
  assert.match(html, /Also compatible: B, C</);
  assert.doesNotMatch(html, /Also compatible: [^<]*D/);
  assert.match(html, /Also plausible: P2 \(75%\), P3 \(70%\)</);
  assert.doesNotMatch(html, /P4 \(/);
  // the candidate table keeps the five best, as before
  const rows = (html.match(/<tr class="(top)?">/g) || []).length;
  assert.equal(rows, 5);
  assert.doesNotMatch(html, /<td><div class="font-bold text-slate-900">F<\/div>/);
});

test('with no confident component the tile shows the two closest references', () => {
  const unsure = spectrum(1, 1, 1, { decision: 'unknown', candidateComponents: [
    { name: 'A', confidence: 40 }, { name: 'B', confidence: 30 }, { name: 'C', confidence: 20 }] });
  const html = W.buildDetailHtml(unsure, 0, {}, ctx);
  assert.match(html, /Closest ref: A \(40%\), B \(30%\)</);
  assert.doesNotMatch(html, /C \(20%\)/);
});

test('element cards keep two decimals and the Non-alloy / Metal labels', () => {
  const html = W.buildDetailHtml(SPECTRA[0], 0, {}, ctx);
  assert.match(html, />8\.63%</);
  assert.match(html, /Non-alloy/);
  assert.match(html, /Metal: 98\.1%/);
  assert.match(html, /Measured Total: <strong>98\.24%<\/strong> \u2022 Alloy Basis Signal: <strong>91\.37%<\/strong>/);
});

test('the CRIN wording is used for the CRIN workspace', () => {
  const html = W.buildDetailHtml(SPECTRA[0], 0, {}, { ...ctx, crin: true });
  assert.match(html, /Probable Direct Injector Source/);
  assert.match(html, /Probable NaP Assembly Station/);
  assert.match(html, /2\. Probable Direct Injector Component/);
  assert.doesNotMatch(html, /Probable Indirect Source/);
});

test('detail follows the selected index: ids, editor and external source of that particle', () => {
  const state = { particles: [
    { spectrumIndices: [1, 2], externalSourcePrediction: { sources: [{ name: 'HPP', share: 0.58 }], noExternalShare: 0.11, basis: 'historic' } },
    { spectrumIndices: [3], externalSourcePrediction: { sources: [{ name: 'Tanks', share: 0.3 }] } },
  ] };
  const a = W.buildDetailHtml(SPECTRA[1], 1, state, { ...ctx, editorOpen: true });
  assert.match(a, /id="spectrum-card-1"/);
  assert.match(a, /id="editor-panel-spec-1" class="el-editor-panel "/);
  assert.match(a, /HPP <small>58%<\/small>/);
  assert.match(a, /ruled out an external source in 11%/);
  assert.doesNotMatch(a, /Tanks/);
  const b = W.buildDetailHtml(SPECTRA[2], 2, state, ctx);
  assert.match(b, /Tanks/);
  assert.match(b, /class="el-editor-panel hidden"/);
});

test('values from the result are escaped', () => {
  const evil = spectrum(1, 1, 1, { family: '<img src=x onerror=alert(1)>', candidateComponents: [{ name: '<script>x</script>', confidence: 1 }] });
  const html = W.buildDetailHtml(evil, 0, {}, ctx) + W.buildListHtml(W.groupSpectra([evil]), 0, {}, '');
  assert.doesNotMatch(html, /<img src=x/);
  assert.doesNotMatch(html, /<script>x/);
});

test('list marks the selected spectrum and can collapse a particle', () => {
  const groups = W.groupSpectra(SPECTRA);
  const html = W.buildListHtml(groups, 2, {}, '');
  assert.equal((html.match(/aria-current="true"/g) || []).length, 1);
  assert.match(html, /data-idx="2" aria-current="true"/);
  const collapsed = W.buildListHtml(groups, 2, { [groups[0].key]: true }, '');
  assert.doesNotMatch(collapsed, /data-idx="0"/);
  assert.match(collapsed, /data-idx="2"/);
  assert.match(W.buildListHtml([], 0, {}, 'xyz'), /No spectrum matches "xyz"/);
});

const EXT = { basis: 'historic analyst reports for this material', noExternalShare: 0.114, sources: [
  { name: 'High Pressure Connector', share: 0.927 }, { name: 'Inlet Connector', share: 0.056 },
  { name: 'Jigs, Fixtures, Tables & Tools', share: 0.015 }, { name: 'High Pressure Pipe (HPP)', share: 0.002 },
  { name: 'Cotton, Tissue, Filter Paper & Threads', share: 0.001 },
] };
for (const crin of [false, true]) {
  test(`external source panel hides 0% entries, explains the shares and keeps the rule-out sentence (crin=${crin})`, () => {
    const html = W.buildDetailHtml(SPECTRA[0], 0, { particles: [{ spectrumIndices: [1, 2, 3], externalSourcePrediction: EXT }] }, { ...ctx, crin });
    assert.match(html, /High Pressure Connector <small>93%<\/small>/);
    assert.match(html, /Inlet Connector <small>6%<\/small>/);
    assert.match(html, /Tables &amp; Tools <small>2%<\/small>/);
    assert.doesNotMatch(html, /High Pressure Pipe/);
    assert.doesNotMatch(html, /Cotton/);
    assert.doesNotMatch(html, /<small>0%<\/small>/);
    assert.match(html, /Percentages are shares among the external sources listed\./);
    assert.match(html, /Analysts ruled out an external source in 11% of comparable historic particles\./);
    assert.match(html, /<span class="wb-ext-basis">\(historic analyst reports for this material\)<\/span>/);
    assert.doesNotMatch(html, /wb-ext-basis"[^>]*style=/);
  });
  test(`external source panel keeps entries without a share and drops an all-0% panel (crin=${crin})`, () => {
    const c = { ...ctx, crin };
    const noShare = W.buildDetailHtml(SPECTRA[0], 0, { particles: [{ spectrumIndices: [1, 2, 3], externalSourcePrediction: { sources: [{ name: 'Tanks' }] } }] }, c);
    assert.match(noShare, /Probable external source/);
    assert.match(noShare, /<span class="wb-chip">Tanks<\/span>/);
    assert.doesNotMatch(noShare, /Percentages are shares/);
    const allZero = W.buildDetailHtml(SPECTRA[0], 0, { particles: [{ spectrumIndices: [1, 2, 3], externalSourcePrediction: { noExternalShare: 0.3, sources: [{ name: 'A', share: 0.004 }, { name: 'B', share: 0.001 }] } }] }, c);
    assert.doesNotMatch(allZero, /Probable external source/);
  });
}

test('CRI component table shows no rule-engine note text; CRIN keeps its basis line', () => {
  const sp = spectrum(1, 1, 1, { candidateComponents: [
    { name: 'NR Nut', confidence: 85, fingerprintQuality: 'MEDIUM', sampleCount: 14,
      notes: 'Component NR Nut is compatible with material family MN_CR_MN_STEEL.; Domain check for Resulphurised' }] });
  const cri = W.buildDetailHtml(sp, 0, {}, ctx);
  assert.match(cri, /NR Nut/);
  assert.doesNotMatch(cri, /is compatible with material family/);
  assert.doesNotMatch(cri, /MN_CR_MN_STEEL/);
  const crin = W.buildDetailHtml(sp, 0, {}, { ...ctx, crin: true });
  assert.match(crin, /is compatible with material family/);
});
