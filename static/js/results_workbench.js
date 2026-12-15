/**
 * static/js/results_workbench.js
 * ==============================
 * Analysis results page (CRI and CRIN), loaded after results.js.
 *
 * Layout: tabs (Spectrum details, All spectra, Historic analyst reports). On "Spectrum details" a
 * searchable list on the left groups the spectra by particle and page, and the right side shows one
 * selected spectrum: summary tiles, extracted elemental composition, and the family, component and
 * indirect-source panels. Selecting another spectrum redraws all of it from the live result.
 *
 * results.js keeps the state (reportPredictionState), the editing and re-predict functions. This file
 * replaces how the per-spectrum cards are drawn (renderSpectrumCards, scrollToSpectrum).
 * The pure helpers are exported under Node for tests/js/results_workbench.test.mjs.
 */
(function (root) {
  'use strict';

  const esc = (v) => String(v === undefined || v === null ? '' : v)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  const arr = (v) => (Array.isArray(v) ? v : []);
  const obj = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {});

  // ------------------------------------------------------------------ pure helpers
  const LABEL_RX = /^\s*Particle\s*#?\s*(\d+)\s*\(\s*Page\s*(\d+)\s*\)\s*[\u2014\u2013-]+\s*(.+?)\s*$/i;

  /** {particleKey, particleTitle, page, title} of a spectrum, from its label ("Particle #1 (Page 1) - Spectrum 1"). */
  function parseLabel(sp, idx) {
    const s = obj(sp);
    const m = LABEL_RX.exec(String(s.label || ''));
    if (m) {
      return { particleKey: `P${m[1]}|${m[2]}`, particleTitle: `Particle ${m[1]} (Page ${m[2]})`,
        particleNo: Number(m[1]), page: Number(m[2]), title: m[3] };
    }
    const page = s.page || 1;
    const site = String(s.siteName || '').trim() || 'Particle';
    return { particleKey: `S${site}|${page}`, particleTitle: `${site} (Page ${page})`, particleNo: null, page,
      title: String(s.label || `Spectrum ${idx + 1}`) };
  }

  /** Statuses use the labels of the existing pages. */
  function statusInfo(decision) {
    const d = String(decision || '').toLowerCase();
    if (d === 'identified') return { cls: 'identified', label: 'Identified' };
    if (d === 'ambiguous') return { cls: 'ambiguous', label: 'Candidate Pool' };
    return { cls: 'unknown', label: 'Needs Review' };
  }

  function candScore(c) {
    const cc = obj(c);
    if (cc.confidence !== undefined && cc.confidence !== null) return cc.confidence;
    return Math.round((cc.compatibility || 0) * 100);
  }

  const REPORT_LIMIT = 6; // CANDIDATE_LIMIT in services/reports/editor.py
  const num = (v) => typeof v === 'number' && Number.isFinite(v);
  /** Python's round(): halves go to the even integer, so 12.5 gives 12 as in the report. */
  const pyRound = (v) => {
    const f = Math.floor(v);
    const d = v - f;
    if (d > 0.5) return f + 1;
    if (d < 0.5) return f;
    return f % 2 === 0 ? f : f + 1;
  };

  /**
   * Injector-component candidates of spectrum `idx` exactly as the report editor offers them
   * (services/reports/editor.py: _predicted_particles + _component_candidates): the candidates of
   * the particle that holds the spectrum, else the result's top-level list; duplicates and
   * candidates without support left out, at most 6. Each item is the candidate plus `pct` and `kind`
   * ("match" for a score, "share" for a share of historic analyst reports). Without a particle or
   * top-level list (e.g. a bare spectrum) the spectrum's own candidates are used.
   */
  function reportCandidates(sp, idx, state) {
    const st = obj(state);
    let src;
    if (arr(st.particles).length) {
      const p = particleFor(st, idx);
      src = p ? arr(p.candidateComponents) : [];
    } else if (Array.isArray(st.candidateComponents)) {
      src = st.candidateComponents;
    } else {
      src = arr(obj(sp).candidateComponents);
    }
    const out = [];
    const seen = new Set();
    for (const raw of src) {
      const c = obj(raw);
      const name = c.name || c.display_name;
      if (!name || seen.has(name)) continue;
      if (c.share === 0 && !c.compatibility) continue;
      let pct = null;
      let kind = null;
      if (num(c.compatibilityPct)) { pct = c.compatibilityPct; kind = 'match'; }
      else if (num(c.confidence)) { pct = c.confidence; kind = 'match'; }
      else if (num(c.compatibility)) { pct = 100 * c.compatibility; kind = 'match'; }
      else if (num(c.share)) { pct = 100 * c.share; kind = 'share'; }
      seen.add(name);
      out.push({ ...c, name, pct: pct === null ? null : pyRound(pct), kind });
      if (out.length >= REPORT_LIMIT) break;
    }
    return out;
  }

  function topComponent(sp) {
    const c = arr(obj(sp).candidateComponents)[0];
    return c ? String(c.name || '') : '';
  }

  function indirectTop(sp) {
    const ind = obj(obj(sp).indirectSourcePrediction);
    const top = ind.topIndirectSource;
    return top && String(ind.decision || '').toLowerCase() !== 'unknown' ? top : null;
  }

  /** Short station name for the list ("Station 11.1 (Pressing Unit ...)" -> "Station 11.1"). */
  function shortStation(name) {
    const m = /^(Station\s*[\d.]+)/i.exec(String(name || ''));
    return m ? m[1] : String(name || '');
  }

  function itemSubtitle(sp) {
    const parts = [];
    const comp = topComponent(sp);
    if (comp) parts.push(comp);
    const top = indirectTop(sp);
    if (top && top.partName) parts.push(shortStation(top.partName));
    return parts.join(' \u00b7 ');
  }

  /** Spectra grouped by particle and page, in the order they first appear. */
  function groupSpectra(spectra) {
    const groups = [];
    const byKey = new Map();
    arr(spectra).forEach((sp, idx) => {
      const p = parseLabel(sp, idx);
      let g = byKey.get(p.particleKey);
      if (!g) {
        g = { key: p.particleKey, title: p.particleTitle, page: p.page, items: [] };
        byKey.set(p.particleKey, g);
        groups.push(g);
      }
      g.items.push({ idx, title: p.title, sp });
    });
    return groups;
  }

  function haystack(item, group) {
    const sp = obj(item.sp);
    const top = indirectTop(sp);
    return [group.title, item.title, sp.label, sp.family, sp.familyCode, topComponent(sp), top && top.partName,
      Object.keys(obj(sp.composition)).join(' ')].join(' ').toLowerCase();
  }

  /** Groups with only the items that match the search text (all of them when it is empty). */
  function filterGroups(groups, query) {
    const q = String(query || '').trim().toLowerCase();
    if (!q) return groups;
    return groups.map((g) => ({ ...g, items: g.items.filter((it) => haystack(it, g).includes(q)) }))
      .filter((g) => g.items.length);
  }

  /** The particle record (with its external source prediction) that holds spectrum `idx`. */
  function particleFor(state, idx) {
    const ps = arr(obj(state).particles);
    const n = idx + 1;
    return ps.find((p) => arr(obj(p).spectrumIndices).includes(n)) || (ps.length === 1 ? ps[0] : null);
  }

  function externalFor(state, idx) {
    const p = particleFor(state, idx);
    const x = obj(p && p.externalSourcePrediction);
    if (arr(x.sources).length) return x;
    const top = obj(obj(state).externalSourcePrediction);
    return !arr(obj(state).particles).length && arr(top.sources).length ? top : null;
  }

  // ------------------------------------------------------------------ html builders
  function statusBadge(decision) {
    const s = statusInfo(decision);
    return `<span class="wb-badge ${s.cls}">${esc(s.label)}</span>`;
  }

  function famTile(sp) {
    const code = sp.familyCode && sp.familyCode !== 'NONE' ? sp.familyCode : '';
    const name = sp.family || 'Unclassified';
    const compat = sp.compatibilityPct !== undefined ? sp.compatibilityPct : 0;
    return `<div class="wb-tile t-family">
      <div class="wb-label">Predicted Material Family</div>
      <div class="wb-tile-main">${code ? `<span class="wb-code">${esc(code)}</span>` : ''}<span class="wb-tile-name">${esc(name)}</span></div>
      <div class="wb-lines"><div class="wb-muted">Compatibility: <strong>${esc(compat)}%</strong>${sp.gradeHint ? ` \u2022 Grade: ${esc(sp.gradeHint)}` : ''}</div></div>
    </div>`;
  }

  const pctText = (c) => (c.pct === null || c.pct === undefined ? '\u2014' : `${c.pct}%`);

  /** `cands`: reportCandidates() of the spectrum, so the tile and the report show the same %. */
  function directTile(sp, cands, crin) {
    const label = crin ? 'Probable Direct Injector Source' : 'Probable Component / Source(s)';
    let body;
    if (cands.length && String(sp.decision || '').toLowerCase() !== 'unknown') {
      const top = cands[0];
      // Same data as the overview table: the score of the top match and the next two names.
      const others = cands.slice(1, 3).map((c) => c.name).filter(Boolean);
      body = `<div class="wb-tile-main"><span class="wb-tile-name">${esc(top.name)}</span><span class="wb-tile-score">(${esc(pctText(top))})</span></div>
        <div class="wb-lines">${others.length ? `<div class="wb-muted">Also compatible: ${esc(others.join(', '))}</div>` : ''}</div>`;
    } else if (cands.length) {
      const names = cands.slice(0, 2).map((c) => `${c.name} (${pctText(c)})`).join(', ');
      body = `<div class="wb-tile-main"><span class="wb-tile-name" style="font-size:14px;color:#475569">No confident internal match</span></div>
        <div class="wb-lines"><div class="wb-muted">Closest ref: ${esc(names)}</div></div>`;
    } else {
      body = '<div class="wb-tile-main"><span class="wb-muted">No confident internal match</span></div>';
    }
    return `<div class="wb-tile t-direct"><div class="wb-label">${label}</div>${body}</div>`;
  }

  function indirectTile(sp, crin) {
    const ind = obj(sp.indirectSourcePrediction);
    const label = crin ? 'Probable NaP Assembly Station' : 'Probable Indirect Source';
    const top = indirectTop(sp);
    let body;
    if (top) {
      const others = arr(ind.candidates).slice(1, 3).map((c) => `${c.partName} (${c.compatibilityPct}%)`);
      const tol = arr(top.withinToleranceElements);
      body = `<div class="wb-tile-main">
          ${!crin && top.material ? `<span class="wb-code" style="background:#1E3A8A">${esc(top.material)}</span>` : ''}
          <span class="wb-tile-name">${esc(top.partName)}</span><span class="wb-tile-score" style="color:#1D4ED8">(${esc(top.compatibilityPct)}%)</span></div>
        <div class="wb-lines">
          ${top.location ? `<div class="wb-muted">Loc: ${esc(top.location)}${tol.length ? ` \u2022 In tol: ${esc(tol.join(', '))}` : ''}</div>` : (tol.length ? `<div class="wb-muted">In tol: ${esc(tol.join(', '))}</div>` : '')}
          ${others.length ? `<div class="wb-muted">Also plausible: ${esc(others.join(', '))}</div>` : ''}
        </div>`;
    } else {
      const fam = ind.indirectFamily || '';
      body = `<div class="wb-tile-main"><span class="wb-tile-name" style="font-size:14px;color:#64748B">Unknown / Inconclusive</span></div>
        <div class="wb-lines"><div class="wb-muted">${fam && fam !== 'Unknown / Inconclusive' ? `Family: ${esc(fam)} (Outside tolerance)` : 'No matching indirect family'}</div></div>`;
    }
    return `<div class="wb-tile t-indirect"><div class="wb-label">${label}</div>${body}</div>`;
  }

  function elementCards(sp) {
    const comp = obj(sp.composition);
    const mb = obj(sp.metalBasisComposition);
    return Object.entries(comp).map(([el, val]) => {
      const sub = mb[el] !== undefined ? `Metal: ${Number(mb[el]).toFixed(1)}%` : 'Non-alloy';
      return `<div class="wb-el" data-el="${esc(el)}">
        <div class="wb-el-top"><span>${esc(el)}</span><small>wt%</small></div>
        <div class="wb-el-val">${Number(val).toFixed(2)}%</div>
        <div class="wb-el-sub">${esc(sub)}</div></div>`;
    }).join('');
  }

  function editorPanel(sp, idx, open, supported) {
    const comp = obj(sp.composition);
    const items = Object.entries(comp).map(([el, val]) => `
      <div class="el-edit-item">
        <div class="flex items-center justify-between">
          <label class="text-xs font-bold text-slate-800">${esc(el)} (wt%)</label>
          <button type="button" onclick="removeElementFromSpectrum(${idx}, '${esc(el)}')" class="text-xs text-slate-400 hover:text-rose-600 font-bold" title="Remove ${esc(el)}">\u00d7</button>
        </div>
        <input type="number" step="0.01" min="0" max="100" id="spec-${idx}-el-${esc(el)}" data-spec-idx="${idx}" data-el-sym="${esc(el)}"
          value="${Number(val).toFixed(2)}" onchange="onSpectrumInputChanged(${idx}, '${esc(el)}', this.value)">
      </div>`).join('');
    const have = new Set(Object.keys(comp));
    const options = arr(supported).filter((it) => !have.has(it.symbol))
      .map((it) => `<option value="${esc(it.symbol)}">${esc(it.symbol)} \u2014 ${esc(it.name)}</option>`).join('');
    return `<div id="editor-panel-spec-${idx}" class="el-editor-panel ${open ? '' : 'hidden'}">
      <div class="flex flex-wrap items-center justify-between gap-2 pb-2.5 border-b border-blue-200">
        <div class="flex items-center gap-2">
          <span class="material-symbols-outlined text-[18px] text-blue-600">tune</span>
          <span class="text-xs font-bold text-slate-900">Edit Spectrum #${idx + 1} Elemental Values (wt%)</span>
          <span class="text-[11px] text-slate-500">\u2014 Modify values, add/remove elements, and click Update &amp; Re-Predict</span>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <div class="flex items-center gap-1">
            <select id="add-el-select-${idx}" class="text-xs rounded-md border border-slate-300 bg-white px-2 py-1 text-slate-800">
              <option value="">+ Add Element...</option>${options}
            </select>
            <button type="button" onclick="addElementToSpectrum(${idx})" class="btn-outline" style="padding: 4px 10px; font-size: 11px;">Add</button>
          </div>
          <button type="button" onclick="autoBalanceFeForSpectrum(${idx})" class="btn-outline" style="padding: 4px 10px; font-size: 11px; color: #1D4ED8;">
            <span class="material-symbols-outlined text-[14px]">balance</span><span>Auto-balance Fe</span></button>
          <button type="button" id="btn-save-spec-${idx}" onclick="saveAndRepredictSingleSpectrum(${idx})" class="btn-red" style="padding: 5px 12px; font-size: 11.5px;">
            <span class="material-symbols-outlined text-[15px]">bolt</span><span>Update &amp; Re-Predict Spectrum #${idx + 1}</span></button>
        </div>
      </div>
      <div class="el-editor-grid">${items}</div>
    </div>`;
  }

  function checksBlock(sp) {
    const checks = arr(sp.checks).filter((c) => c && c.element);
    if (!checks.length) return '';
    const li = checks.slice(0, 14).map((c) => `<li><span class="${c.passed ? 'ok' : 'warn'}">${c.passed ? '\u2713' : '!'}</span> ${esc(c.element)}: ${esc(c.detail || c.kind || '')}</li>`).join('');
    return `<details class="wb-checks"><summary>Element checks (${checks.length})</summary><ul>${li}</ul></details>`;
  }

  function familyPanel(sp) {
    const compat = sp.compatibilityPct || 0;
    const barCls = compat >= 70 ? '#059669' : (compat >= 45 ? '#F59E0B' : '#94A3B8');
    const notes = arr(sp.caveats).slice(0, 3).map((c) => `<div class="wb-note"><span class="material-symbols-outlined">info</span><span>${esc(c)}</span></div>`).join('');
    return `<div class="wb-panel">
      <div class="flex items-center justify-between gap-2">
        <h3>1. Predicted Material Family</h3>
        <span class="wb-code">${esc(sp.familyCode && sp.familyCode !== 'NONE' ? sp.familyCode : 'UNCLASSIFIED')}</span>
      </div>
      <div class="text-lg font-black text-slate-900 mt-2" style="line-height:1.25">${esc(sp.family || 'Unclassified / Needs Review')}</div>
      <div class="wb-muted mt-1">Grade / Specification Hint: <strong>${esc(sp.gradeHint || 'Empirical Reference Band')}</strong></div>
      <div class="wb-compat">
        <div class="flex items-center justify-between text-xs"><span class="font-semibold text-slate-600">Stoichiometric Compatibility</span>
          <span class="font-mono-code font-bold text-slate-900">${esc(compat)}%</span></div>
        <div class="wb-bar"><span style="width:${Math.min(100, Math.max(5, compat))}%;background:${barCls}"></span></div>
      </div>
      ${sp.reason ? `<p class="wb-muted mt-2.5">${esc(sp.reason)}</p>` : ''}
      ${notes}
      ${checksBlock(sp)}
    </div>`;
  }

  /** `cands`: reportCandidates() of the spectrum; the five best are listed, with the report's %. */
  function directPanel(cands, crin) {
    const title = crin ? '2. Probable Direct Injector Component' : '2. Probable Component / Source(s)';
    const rows = cands.slice(0, 5).map((c, i) => {
      const quality = c.fingerprintQuality || (c.kind === 'share' ? 'HISTORIC' : 'REF');
      const support = Math.round(Number(c.sampleCount !== undefined ? c.sampleCount : c.historicSupport) || 0);
      const tip = c.kind === 'share' ? 'Share of comparable historic analyst reports' : 'Match score';
      return `<tr class="${i === 0 ? 'top' : ''}">
        <td class="rank">#${i + 1}</td>
        <td><div class="font-bold text-slate-900">${esc(c.name)}</div>${crin && c.notes ? `<div class="wb-muted-sm wb-clamp" title="${esc(c.notes)}">${esc(c.notes)}</div>` : ''}</td>
        <td><span class="wb-code" style="background:#F1F5F9;color:#334155;font-weight:700">${esc(quality)} (${esc(support)})</span></td>
        <td class="num" title="${esc(tip)}">${esc(pctText(c))}</td></tr>`;
    }).join('');
    return `<div class="wb-panel">
      <div class="flex items-center justify-between gap-2">
        <h3 style="color:#ED0007">${title}</h3>
        <span class="wb-muted-sm">${cands.length} Candidate${cands.length === 1 ? '' : 's'}</span>
      </div>
      ${rows ? `<div class="wb-scroll"><table class="wb-table"><thead><tr><th>Rank</th><th>Component / Source</th><th>Reference Support</th><th style="text-align:right">Match</th></tr></thead><tbody>${rows}</tbody></table></div>`
        : '<div class="text-sm font-bold text-slate-600 mt-2">No single internal component uniquely confirmed</div>'}
    </div>`;
  }

  function externalPanel(x) {
    if (!x) return '';
    const list = arr(x.sources).filter((s) => typeof s.share !== 'number' || Math.round(s.share * 100) >= 1).slice(0, 8);
    if (!list.length) return '';
    const chips = list.map((s) => `<span class="wb-chip">${esc(s.name)}${typeof s.share === 'number' ? ` <small>${esc(Math.round(s.share * 100))}%</small>` : ''}</span>`).join('');
    const basis = list.some((s) => typeof s.share === 'number')
      ? '<div class="wb-muted-sm mt-2">Percentages are shares among the external sources listed.</div>' : '';
    const none = typeof x.noExternalShare === 'number'
      ? `<div class="wb-muted-sm mt-2">Analysts ruled out an external source in ${esc(Math.round(x.noExternalShare * 100))}% of comparable historic particles.</div>` : '';
    return `<div class="wb-panel">
      <h3>Probable external source ${x.basis ? `<span class="wb-ext-basis">(${esc(x.basis)})</span>` : ''}</h3>
      <div class="wb-ext-list">${chips}</div>${basis}${none}</div>`;
  }

  /**
   * Whole right-hand side for spectrum `idx`. ctx: {crin, editorOpen, supported, indirectBox(sp)}.
   */
  function buildDetailHtml(sp, idx, state, ctx) {
    const c = ctx || {};
    const s = obj(sp);
    const cands = reportCandidates(s, idx, state);
    const p = parseLabel(s, idx);
    const comp = obj(s.composition);
    const total = Object.values(comp).reduce((a, v) => a + (parseFloat(v) || 0), 0);
    const alloy = s.alloyTotalPct !== undefined ? s.alloyTotalPct : total.toFixed(1);
    const title = p.particleNo ? `Particle ${p.particleNo} \u00b7 ${p.title}` : (s.label || `Spectrum ${idx + 1}`);
    const meta = [`Page ${s.page || 1}`, esc(s.siteName || 'Site 1')];
    if (s.chemistryMeta) meta.push(`Report Chemistry: <strong>${esc(s.chemistryMeta)}</strong>`);
    if (s.surfaceCoatingMeta) meta.push(`Coating: <strong>${esc(s.surfaceCoatingMeta)}</strong>`);
    const open = !!c.editorOpen;
    return `<div id="spectrum-card-${idx}" class="wb-detail-inner" style="display:contents" data-spec="${idx}">
      <div class="wb-panel">
        <div class="wb-head">
          <div class="min-w-0">
            <h2>${esc(title)}</h2>
            <div class="wb-muted">${meta.join(' \u2022 ')}</div>
          </div>
          <div class="flex flex-wrap items-center gap-2.5">
            ${statusBadge(s.decision)}
            <span class="px-2.5 py-1 rounded-md bg-white border border-slate-200 font-mono-code text-xs font-bold text-slate-800">Compatibility: ${esc(s.compatibilityPct || 0)}%</span>
            <button type="button" onclick="toggleSpectrumEditor(${idx})" class="${open ? 'btn-navy' : 'btn-outline'}">
              <span class="material-symbols-outlined text-[15px]">${open ? 'expand_less' : 'edit'}</span>
              <span>${open ? 'Close Editor' : 'Edit Spectrum Values'}</span>
            </button>
          </div>
        </div>
      </div>
      <div class="wb-tiles">${famTile(s)}${directTile(s, cands, !!c.crin)}${indirectTile(s, !!c.crin)}</div>
      <div class="wb-panel">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <span class="wb-label" style="font-size:12px;color:#475569">Extracted Elemental Composition (wt%)</span>
          <span class="wb-muted-sm">Measured Total: <strong>${total.toFixed(2)}%</strong> \u2022 Alloy Basis Signal: <strong>${esc(alloy)}%</strong></span>
        </div>
        ${editorPanel(s, idx, open, c.supported)}
        <div class="wb-els">${elementCards(s)}</div>
      </div>
      <div class="wb-cols">
        ${familyPanel(s)}${directPanel(cands, !!c.crin)}${typeof c.indirectBox === 'function' ? c.indirectBox(s) : ''}
      </div>
      ${externalPanel(externalFor(state, idx))}
    </div>`;
  }

  function buildListHtml(groups, selected, collapsed, query) {
    if (!groups.length) return `<div class="wb-empty">${query ? `No spectrum matches "${esc(query)}".` : 'No spectra.'}</div>`;
    return groups.map((g) => {
      const open = !!query || !collapsed[g.key] || g.items.some((it) => it.idx === selected);
      const items = open ? g.items.map((it) => {
        const st = statusInfo(it.sp.decision);
        const sub = itemSubtitle(it.sp);
        return `<button type="button" class="wb-item" role="option" data-idx="${it.idx}" aria-current="${it.idx === selected}" title="${esc(it.sp.label || '')}">
          <span class="wb-item-main">
            <span class="wb-item-title"><span>${esc(it.title)}</span><span class="wb-badge ${st.cls}">${esc(st.label)}</span></span>
            <span class="wb-item-sub block">${esc(sub || it.sp.family || '')}</span>
          </span><span class="material-symbols-outlined wb-go">chevron_right</span></button>`;
      }).join('') : '';
      return `<div class="wb-group" data-group="${esc(g.key)}">
        <button type="button" class="wb-group-head" aria-expanded="${open}" data-group-toggle="${esc(g.key)}">
          <span class="material-symbols-outlined wb-chev">expand_more</span><span>${esc(g.title)}</span>
          <span class="wb-group-count">${g.items.length} ${g.items.length === 1 ? 'spectrum' : 'spectra'}</span></button>
        ${items}</div>`;
    }).join('');
  }

  const api = { parseLabel, statusInfo, groupSpectra, filterGroups, itemSubtitle, particleFor, externalFor,
    buildDetailHtml, buildListHtml, shortStation, candScore, reportCandidates };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.ResultsWorkbench = api;

  // ------------------------------------------------------------------ browser only
  if (typeof document === 'undefined') return;

  const wb = { selected: 0, query: '', collapsed: {}, pane: 'details' };
  root.__wb = wb;
  const $ = (id) => document.getElementById(id);
  const state = () => (typeof reportPredictionState !== 'undefined' ? reportPredictionState : null);
  const spectra = () => arr(obj(state()).perSpectrum);
  const isCrin = () => root.CRIN_MODE === true;
  {
    const m = /^#spectrum-(\d+)$/.exec((root.location && root.location.hash) || '');
    if (m) wb.selected = Math.max(0, Number(m[1]) - 1);
  }

  function ensureSelection() {
    const n = spectra().length;
    if (wb.selected >= n) wb.selected = Math.max(0, n - 1);
    if (wb.selected < 0) wb.selected = 0;
  }

  function renderList() {
    const host = $('wb-list');
    if (!host) return;
    const top = host.scrollTop;
    const groups = filterGroups(groupSpectra(spectra()), wb.query);
    host.innerHTML = buildListHtml(groups, wb.selected, wb.collapsed, wb.query.trim());
    host.scrollTop = top;
  }

  function renderDetail() {
    const host = $('wb-detail');
    if (!host) return;
    const sp = spectra()[wb.selected];
    if (!sp) { host.innerHTML = '<div class="wb-panel wb-muted">No spectrum selected.</div>'; return; }
    const open = typeof openEditorIndices !== 'undefined' && openEditorIndices.has(wb.selected);
    host.innerHTML = buildDetailHtml(sp, wb.selected, state(), {
      crin: isCrin(),
      editorOpen: open,
      supported: typeof getSupportedElements === 'function' ? getSupportedElements() : [],
      indirectBox: typeof buildIndirectCardBoxHtml === 'function' ? (s) => `<div class="wb-panel" style="padding:0;border:none;background:transparent">${buildIndirectCardBoxHtml(s)}</div>` : null,
    });
  }

  function renderPaneCounts() {
    const c = $('summary-badge-count');
    if (c) c.textContent = spectra().length ? `(${spectra().length})` : '';
  }

  function setPane(name) {
    wb.pane = name;
    ['details', 'all', 'historic'].forEach((p) => {
      const sec = $(`wb-pane-${p}`);
      const tab = $(`wb-tab-${p}`);
      if (sec) sec.hidden = p !== name;
      if (tab) tab.setAttribute('aria-selected', String(p === name));
    });
    if (name === 'historic') {
      const panel = $('particle-panel');
      const empty = $('wb-historic-empty');
      if (empty) empty.classList.toggle('hidden', !(panel && panel.classList.contains('hidden')));
    }
  }

  function select(idx, opts) {
    const n = spectra().length;
    if (!n) return;
    wb.selected = Math.min(Math.max(0, idx), n - 1);
    renderList();
    renderDetail();
    document.querySelectorAll('.spectrum-summary-row').forEach((row, i) => row.classList.toggle('selected-spectrum-row', i === wb.selected));
    try { history.replaceState(null, '', `#spectrum-${wb.selected + 1}`); } catch (e) { /* file:// or sandbox */ }
    if (opts && opts.focus) {
      const b = document.querySelector(`#wb-list .wb-item[data-idx="${wb.selected}"]`);
      if (b) b.focus();
    }
  }

  // ---- replace the old per-spectrum cards ----
  root.renderSpectrumCards = function renderSpectrumCards() {
    ensureSelection();
    renderList();
    renderDetail();
    renderPaneCounts();
  };

  root.scrollToSpectrum = function scrollToSpectrum(idx) {
    setPane('details');
    select(Number(idx));
    const d = $('wb-detail');
    if (d && d.getBoundingClientRect().top < 0 && d.scrollIntoView) d.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  function visibleIdxs() {
    return Array.from(document.querySelectorAll('#wb-list .wb-item')).map((b) => Number(b.dataset.idx));
  }

  function wire() {
    const list = $('wb-list');
    if (!list) return;
    list.addEventListener('click', (ev) => {
      const item = ev.target.closest('.wb-item');
      if (item) { select(Number(item.dataset.idx)); return; }
      const g = ev.target.closest('[data-group-toggle]');
      if (g) {
        const key = g.dataset.groupToggle;
        wb.collapsed[key] = !wb.collapsed[key];
        renderList();
      }
    });
    list.addEventListener('keydown', (ev) => {
      if (ev.key !== 'ArrowDown' && ev.key !== 'ArrowUp') return;
      const ids = visibleIdxs();
      const at = ids.indexOf(wb.selected);
      if (!ids.length) return;
      ev.preventDefault();
      const next = ids[Math.min(ids.length - 1, Math.max(0, at + (ev.key === 'ArrowDown' ? 1 : -1)))];
      select(next, { focus: true });
    });
    const q = $('wb-search');
    if (q) q.addEventListener('input', () => { wb.query = q.value; renderList(); });
    document.querySelectorAll('.wb-tab[data-pane]').forEach((t) => t.addEventListener('click', () => setPane(t.dataset.pane)));
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
  else wire();
})(typeof window !== 'undefined' ? window : globalThis);
