/**
 * static/js/particle_panel.js
 * ===========================
 * Particle analysis panel for the results and history pages.
 *
 * Renders the CRIN particle payload (`particles`, `predictionModel`,
 * `predictionEngine`, `ruleSet`, `ruleEngine`) and the CRI `historicParticle`
 * block. Pure functions: `renderParticlePanelHtml(payload)` returns an HTML
 * string and never throws; every missing value is shown as "not available";
 * all text goes through `escapeHtml`. Under Node the functions are exported
 * for tests (tests/js/particle_panel.test.mjs).
 */
(function (root) {
  'use strict';

  const NA = 'not available';

  function escapeHtml(str) {
    return String(str === undefined || str === null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function isMissing(v) {
    if (v === undefined || v === null) return true;
    if (typeof v === 'number') return Number.isNaN(v);
    if (typeof v === 'string') return v.trim() === '';
    if (Array.isArray(v)) return v.length === 0;
    if (typeof v === 'object') return Object.keys(v).length === 0;
    return false;
  }

  /** "not available" for missing values, otherwise the escaped text. */
  function notAvailable(v) {
    if (isMissing(v)) return NA;
    if (typeof v === 'object') {
      try { return escapeHtml(JSON.stringify(v)); } catch (e) { return NA; }
    }
    return escapeHtml(v);
  }

  function pct(v) {
    if (typeof v !== 'number' || Number.isNaN(v)) return NA;
    return `${escapeHtml(Math.round(v))}%`;
  }

  function arr(v) { return Array.isArray(v) ? v : []; }
  function obj(v) { return v && typeof v === 'object' && !Array.isArray(v) ? v : {}; }

  const BADGE = {
    identified: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    ambiguous: 'bg-amber-50 text-amber-800 border-amber-200',
    unknown: 'bg-slate-100 text-slate-700 border-slate-300',
    insufficient_data: 'bg-slate-100 text-slate-700 border-slate-300',
  };

  function decisionBadge(decision) {
    const d = typeof decision === 'string' ? decision.toLowerCase() : '';
    const cls = BADGE[d] || 'bg-slate-100 text-slate-700 border-slate-300';
    return `<span class="pp-decision px-2 py-0.5 rounded-full border text-[11px] font-bold uppercase ${cls}">${notAvailable(decision)}</span>`;
  }

  function row(label, valueHtml) {
    return `<div class="flex gap-2"><dt class="text-slate-500 min-w-[140px]">${escapeHtml(label)}</dt><dd class="text-slate-800">${valueHtml}</dd></div>`;
  }

  function candidatesTable(cands) {
    const list = arr(cands);
    if (!list.length) return `<p class="text-xs text-slate-500">Candidate components: ${NA}</p>`;
    const body = list.map((c, i) => {
      const cc = obj(c);
      const pctVal = typeof cc.compatibilityPct === 'number' ? pct(cc.compatibilityPct)
        : (typeof cc.share === 'number' ? `${escapeHtml(Math.round(cc.share * 100))}% share` : NA);
      return `<tr class="border-t border-slate-100">
        <td class="py-1 pr-2 text-slate-400">${i + 1}</td>
        <td class="py-1 pr-2 font-semibold text-slate-800">${notAvailable(cc.name)}</td>
        <td class="py-1 pr-2 font-mono text-[11px] text-slate-500">${notAvailable(cc.component_id)}</td>
        <td class="py-1 pr-2">${pctVal}</td>
        <td class="py-1 pr-2 text-slate-600">${notAvailable(cc.notes)}</td>
        <td class="py-1 text-slate-600">${notAvailable(cc.basis)}</td>
      </tr>`;
    }).join('');
    return `<table class="pp-candidates w-full text-xs mt-2">
      <thead><tr class="text-left text-slate-500"><th>#</th><th>Component</th><th>Id</th><th>Score</th><th>Notes</th><th>Basis</th></tr></thead>
      <tbody>${body}</tbody></table>`;
  }

  function alternativesText(alts) {
    const list = arr(alts);
    if (!list.length) return NA;
    return list.map((a) => {
      const aa = obj(a);
      const p = typeof aa.probability === 'number' ? ` (p=${escapeHtml(aa.probability.toFixed(2))})` : '';
      return `${notAvailable(aa.label || aa.family_code || aa.familyCode)}${p}`;
    }).join(', ');
  }

  function particleCard(p, idx) {
    const pp = obj(p);
    const indices = arr(pp.spectrumIndices).map((i) => escapeHtml(i)).join(', ');
    const basis = obj(pp.medianMetalBasis);
    const basisText = Object.keys(basis).length
      ? Object.entries(basis).map(([k, v]) => `${escapeHtml(k)} ${escapeHtml(typeof v === 'number' ? v.toFixed(2) : v)}`).join(' · ')
      : NA;
    return `<div class="pp-particle border border-slate-200 rounded-lg p-4" data-particle="${idx}">
      <div class="flex flex-wrap items-center gap-3">
        <span class="text-sm font-bold text-slate-900">${notAvailable(pp.siteName || (pp.particleIndex ? `Particle ${pp.particleIndex}` : ''))}</span>
        ${decisionBadge(pp.decision)}
        <span class="text-xs text-slate-500">spectra: ${indices || NA}</span>
      </div>
      <dl class="mt-2 grid gap-1 text-xs">
        ${row('Material family', notAvailable(pp.materialFamily))}
        ${row('Family code', notAvailable(pp.familyCode))}
        ${row('Grade hint', notAvailable(pp.gradeHint))}
        ${row('Confidence', pct(pp.confidencePct))}
        ${row('External material', typeof pp.isExternal === 'boolean' ? (pp.isExternal ? 'yes (not an injector material)' : 'no') : NA)}
        ${row('Alternatives', alternativesText(pp.alternatives))}
        ${row('Historic particles', notAvailable(pp.historicParticles))}
        ${row('Median metal basis', basisText)}
        ${row('Reason', notAvailable(pp.reason))}
      </dl>
      ${candidatesTable(pp.candidateComponents)}
      ${externalSourcesBlock(pp.externalSourcePrediction)}
    </div>`;
  }

  /** Probable external sources (HPP, high-pressure connector, plant equipment...) from historic reports. */
  function externalSourcesBlock(x) {
    const xx = obj(x);
    const list = arr(xx.sources);
    if (!list.length) {
      return `<p class="pp-external text-xs text-slate-500">Probable external source: ${NA}</p>`;
    }
    const items = list.map((s, i) => {
      const ss = obj(s);
      const share = typeof ss.share === 'number' ? `${escapeHtml(Math.round(ss.share * 100))}%` : NA;
      return `<li class="flex gap-2"><span class="text-slate-400">${i + 1}.</span>
        <span class="font-semibold text-slate-800">${notAvailable(ss.name)}</span>
        <span class="text-slate-500">${share}</span></li>`;
    }).join('');
    const none = typeof xx.noExternalShare === 'number'
      ? `<p class="text-[11px] text-slate-500 mt-1">Analysts ruled out an external source in ${escapeHtml(Math.round(xx.noExternalShare * 100))}% of comparable historic particles.</p>`
      : '';
    return `<div class="pp-external mt-2 text-xs">
      <div class="font-semibold text-slate-700">Probable external source <span class="font-normal text-slate-500">(${notAvailable(xx.basis)})</span></div>
      <ol class="mt-1 space-y-0.5">${items}</ol>${none}</div>`;
  }

  function ruleEngineBlock(re) {
    if (isMissing(re) || typeof re !== 'object') {
      return `<div class="pp-rule-engine text-xs text-slate-500">Rule engine: ${NA}</div>`;
    }
    const r = obj(re);
    return `<details class="pp-rule-engine border border-slate-200 rounded-lg p-3 text-xs">
      <summary class="cursor-pointer font-semibold text-slate-700">Rule engine (spectrum-level) result</summary>
      <dl class="mt-2 grid gap-1">
        ${row('Decision', notAvailable(r.decision))}
        ${row('Material family', notAvailable(r.materialFamily))}
        ${row('Family code', notAvailable(r.familyCode))}
        ${row('Primary component', notAvailable(r.primary_component))}
      </dl>
      ${candidatesTable(r.candidateComponents)}
    </details>`;
  }

  /** Full panel HTML for a result payload. Never throws. */
  function renderParticlePanelHtml(payload) {
    try {
      const pl = obj(payload);
      let particles = arr(pl.particles);
      if (!particles.length && pl.historicParticle && typeof pl.historicParticle === 'object') {
        const h = obj(pl.historicParticle);
        particles = [{
          siteName: 'Pooled particle (CRI historic model)', spectrumIndices: arr(pl.perSpectrum).map((s, i) => i + 1),
          decision: h.decision, materialFamily: h.materialFamily, familyCode: h.familyCode,
          confidencePct: h.confidencePct, isExternal: h.isExternal, alternatives: h.alternatives,
          historicParticles: h.historicParticles, medianMetalBasis: h.medianMetalBasis, reason: h.reason,
          candidateComponents: h.candidateComponents, gradeHint: '',
          externalSourcePrediction: pl.externalSourcePrediction,
        }];
      }
      const engine = obj(pl.predictionEngine);
      const rs = obj(pl.ruleSet);
      const header = `<dl class="grid gap-1 text-xs">
        ${row('Prediction model', notAvailable(typeof pl.predictionModel === 'string' ? pl.predictionModel : (pl.historicParticle ? 'cri_historic_particle_model' : '')))}
        ${row('Prediction engine', notAvailable(engine.label || engine.id))}
        ${row('Rule set version', isMissing(rs) ? NA : `${notAvailable(rs.version)}${rs.isDefault ? ' (shipped defaults)' : ''}`)}
        ${row('Particles', notAvailable(particles.length || pl.particleCount))}
      </dl>`;
      const cards = particles.length
        ? particles.map((p, i) => particleCard(p, i)).join('')
        : `<p class="text-xs text-slate-500">Particle analysis: ${NA}</p>`;
      return `<section class="pp-panel space-y-3" aria-label="Particle analysis">
        <h3 class="text-sm font-bold uppercase tracking-wider text-slate-800">Particle analysis (historic analyst reports)</h3>
        ${header}
        ${cards}
        ${ruleEngineBlock(pl.ruleEngine)}
      </section>`;
    } catch (e) {
      return `<section class="pp-panel"><p class="text-xs text-slate-500">Particle analysis ${NA}</p></section>`;
    }
  }

  /** Render into #particle-panel (no-op when the page has no container). */
  function renderParticlePanel(payload, doc) {
    const d = doc || (typeof document !== 'undefined' ? document : null);
    if (!d) return;
    const el = d.getElementById('particle-panel');
    if (!el) return;
    const pl = obj(payload);
    const hasData = arr(pl.particles).length || pl.historicParticle || pl.ruleEngine || pl.predictionModel;
    el.innerHTML = hasData ? renderParticlePanelHtml(payload) : '';
    if (el.classList) el.classList.toggle('hidden', !hasData);
  }

  const api = { renderParticlePanelHtml, renderParticlePanel, notAvailable, escapeHtml, NA };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  }
  root.ParticlePanel = api;
  root.renderParticlePanelHtml = renderParticlePanelHtml;
  root.renderParticlePanel = renderParticlePanel;
})(typeof window !== 'undefined' ? window : globalThis);
