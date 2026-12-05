"""
services/prediction/engine.py
=============================
Wraps rule_engine.scoring for single and multi-spectrum particle prediction,
component-level ranking from statistical fingerprints, conflict detection,
and analysis history persistence.
"""

import json
import logging
import math
import secrets
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("dhatu_bodh")

from apps.history.models import AnalysisHistory
from rule_engine.normalize import normalize_spectrum
from rule_engine.scoring import (
    Decision,
    Prediction,
    predict_particle,
    predict_spectrum,
)
from rule_engine.component_scoring import (
    ComponentScore,
    decide_component,
    rank_components,
)
from rule_engine.conflict_detector import detect_conflict, ConflictResult
from services.audit.logger import log_event
from services.knowledge.kb import format_material_family, get_all_families_mapped, get_kb


def format_candidate_component(
    cand: ComponentScore,
    family_id: str,
    grade_hint: str = "",
    is_top: bool = False,
) -> Dict[str, Any]:
    """Format a ComponentScore into a clean, honest candidate record."""
    compat_pct = round(cand.compatibility * 100)
    
    notes = (
        f"Statistical match to {cand.display_name} reference fingerprint ({cand.fingerprint_quality} confidence, "
        f"{cand.sample_count} spectra). Evidence sufficiency: {cand.evidence_sufficiency * 100:.0f}%."
    )

    return {
        "id": f"cand-{cand.component_id.lower().replace('_', '-')}",
        "name": cand.display_name,
        "component_id": cand.component_id,
        "partNumber": cand.component_id,
        "category": f"{cand.fingerprint_quality} Quality Reference ({cand.sample_count} spectra)",
        "nominalAlloy": grade_hint or "Empirical Reference",
        "confidence": compat_pct,
        "compatibility": round(cand.compatibility, 4),
        "sampleCount": cand.sample_count,
        "fingerprintQuality": cand.fingerprint_quality,
        "decision": cand.decision,
        "matchedElements": cand.matched_elements,
        "missingElements": cand.missing_elements,
        "evidenceSufficiency": round(cand.evidence_sufficiency, 3),
        "elementDistances": {k: round(v, 2) for k, v in cand.element_distances.items()},
        "notes": notes,
        "isTopMatch": is_top,
    }


def _allowed_component_names(rules) -> Optional[set]:
    """Lower-case display names of components of the enabled families, when the
    rule set disables families or edits component lists (else None = no filter)."""
    fams = (rules.overrides.get("families") or {}) if rules is not None else {}
    if not any(s.get("enabled") is False or "components" in s or "low_prior_components" in s for s in fams.values()):
        return None
    from services.rules.ruleset import build_cri_kb

    kb = build_cri_kb(rules)
    return {str(n).strip().lower() for f in kb.families.values() for n in f.get("components", [])}


def predict_single_spectrum_full(
    spec: Dict[str, float],
    spec_index: int,
    spec_meta: Optional[Dict[str, Any]],
    fallback_elements: List[str],
    kb: Any,
    declared_material: Optional[str] = None,
    chemistry: Optional[str] = None,
    surface_coating: Optional[str] = None,
    location: Optional[str] = None,
    ruleset: Any = None,
) -> Dict[str, Any]:
    """Run full Material Family + Component + ISP v2 prediction for a single spectrum.

    ``ruleset`` (None = active rule set of the CRI workspace) supplies the
    in-memory knowledge base, thresholds and component tiers; with the shipped
    defaults the result is unchanged.
    """
    from services.rules.ruleset import (
        build_cri_kb, cri_component_thresholds, cri_component_tiers, cri_scoring_params, resolve,
    )

    rules = resolve("cri", ruleset)
    if not rules.is_default:
        kb = build_cri_kb(rules)
    params = cri_scoring_params(rules)
    comp_min_compat, comp_min_margin = cri_component_thresholds(rules)
    allowed_names = _allowed_component_names(rules)
    meta = spec_meta or {}
    spec_elements = meta.get("analysed_elements") or list(spec.keys()) or fallback_elements
    for k in spec.keys():
        if k not in spec_elements:
            spec_elements = list(spec_elements) + [k]

    single_pred: Prediction = predict_spectrum(
        spec,
        analysed_elements=spec_elements,
        knowledge=kb,
        params=params,
    )
    norm_spec = normalize_spectrum(spec, analysed_elements=spec_elements)
    top_fam = single_pred.top
    dec_val = single_pred.decision.value

    if top_fam and dec_val == Decision.IDENTIFIED.value:
        cand_fam_ids = [top_fam.family_id]
    elif dec_val == Decision.AMBIGUOUS.value and single_pred.families:
        cand_fam_ids = [f.family_id for f in single_pred.families]
    else:
        cand_fam_ids = list(kb.families.keys())

    raw_ranked = [
        c for c in rank_components(
            spectrum=norm_spec,
            candidate_family_ids=cand_fam_ids,
            top_n=10,
            kb=kb,
            allowed_ids=cri_component_tiers(rules, cand_fam_ids),
        )
        if "hpp" not in c.display_name.lower()
    ]
    comp_dec_str, _ = decide_component(raw_ranked, comp_min_compat, comp_min_margin)

    spec_chem = meta.get("chemistry") or chemistry or declared_material
    spec_coat = meta.get("surface_coating") or surface_coating

    spec_isp = None
    try:
        from isp.runtime import predict_internal_source_dict
        spec_isp = predict_internal_source_dict(
            spectra_inputs=[spec],
            chemistry_raw=spec_chem,
            surface_coating_raw=spec_coat,
            location_raw=location,
            site_uid=f"spec_{spec_index}",
        )
        if spec_isp and isinstance(spec_isp.get("candidates"), list):
            spec_isp["candidates"] = [
                c for c in spec_isp["candidates"]
                if "hpp" not in str(c.get("component_name", "")).lower()
                and (allowed_names is None or str(c.get("component_name", "")).strip().lower() in allowed_names)
            ]
    except Exception as isp_err:
        logger.warning("ISP v2 per-spectrum prediction failed: %s", isp_err)

    spec_candidates: List[Dict[str, Any]] = []
    seen_names = set()

    # For F6a (Cu-Sn bronze), keep CRI Sealing ring first; for steel families, prioritize validated ISP v2 internal sources
    fam_code = top_fam.family_id if top_fam else "NONE"
    if spec_isp and spec_isp.get("candidates") and fam_code not in ("F6a", "F6b"):
        for isp_c in spec_isp["candidates"][:6]:
            cname = str(isp_c.get("component_name", ""))
            if not cname or cname.lower() in seen_names:
                continue
            seen_names.add(cname.lower())
            compat = float(isp_c.get("compatibility_score", 0.0))
            compat_pct = round(compat * 100)
            hist_sites = int(isp_c.get("historical_sites", 0))
            t_lvl = int(isp_c.get("trust_level", 1))
            q_label = "HIGH" if hist_sites >= 15 else ("MEDIUM" if hist_sites >= 5 else "LOW")
            reasons = isp_c.get("rule_reasons") or []
            note_str = (
                "; ".join(reasons[:2])
                if reasons
                else f"Validated ISP v2 internal source (Level {t_lvl}, {hist_sites} reference sites)."
            )
            spec_candidates.append({
                "id": f"cand-{ str(isp_c.get('component_id', cname)).lower().replace('_', '-') }",
                "name": cname,
                "component_id": str(isp_c.get("component_id", cname)),
                "partNumber": str(isp_c.get("component_id", cname)),
                "category": f"{q_label} Quality Reference ({hist_sites} sites)",
                "nominalAlloy": (top_fam.grade_hint if top_fam else "") or "Empirical Reference",
                "confidence": compat_pct,
                "compatibility": round(compat, 4),
                "sampleCount": hist_sites,
                "fingerprintQuality": q_label,
                "decision": "identified" if spec_isp.get("prediction_status") == "HIGH_CONFIDENCE" else "ambiguous",
                "matchedElements": isp_c.get("supporting_elements") or list(spec.keys()),
                "missingElements": isp_c.get("contradicting_elements") or [],
                "evidenceSufficiency": 1.0,
                "elementDistances": {},
                "notes": note_str,
                "isTopMatch": (len(spec_candidates) == 0),
            })

    for c_idx, cand in enumerate(raw_ranked):
        if cand.display_name.lower() in seen_names:
            continue
        seen_names.add(cand.display_name.lower())
        spec_candidates.append(
            format_candidate_component(
                cand=cand,
                family_id=top_fam.family_id if top_fam else "REF",
                grade_hint=top_fam.grade_hint if top_fam else "",
                is_top=(len(spec_candidates) == 0),
            )
        )
    spec_top_cand = spec_candidates[0] if spec_candidates else None

    spec_conflict = detect_conflict(
        declared_material=declared_material or spec_chem,
        prediction_family_id=top_fam.family_id if top_fam else None,
        prediction_family_label=top_fam.label if top_fam else None,
    )

    # Separate Indirect Material Source Rule Engine (Cleaning Area Reference)
    indirect_pred = None
    try:
        from indirect_engine.engine import predict_indirect_source
        indirect_pred = predict_indirect_source(spec)
    except Exception as ind_err:
        print(f"Warning: Indirect Source Engine error: {ind_err}")

    checks_list = [chk.to_dict() for chk in top_fam.checks] if top_fam else []
    fam_label = top_fam.label if top_fam else "Unclassified / Needs Review"

    return {
        "index": spec_index,
        "spectrumIndex": spec_index,
        "spectrumId": str(meta.get("spectrum_id", spec_index)),
        "label": meta.get("label") or f"Spectrum {spec_index}",
        "siteName": meta.get("site_name") or meta.get("siteName") or "Site 1",
        "tableName": meta.get("table_name") or "EDS Spectrum Table",
        "page": meta.get("page", 1),
        "analysedElements": spec_elements,
        "values": spec,
        "composition": spec,
        "rawTableValues": meta.get("raw_table_values") or spec,
        "metalBasisComposition": {
            k: round(r.metal_wt, 2)
            for k, r in norm_spec.readings.items()
            if r.metal_wt is not None
        },
        "alloyTotalPct": round(norm_spec.alloy_total, 2),
        "chemistryMeta": spec_chem,
        "surfaceCoatingMeta": spec_coat,
        "length_um": meta.get("length_um", ""),
        "width_um": meta.get("width_um", ""),
        "particleDetails": meta.get("particle_details", {}),
        "probableInjectorSource": meta.get("probable_injector_source", ""),
        "probableIndirectSource": meta.get("probable_indirect_source", ""),
        "probableExternalSource": meta.get("probable_external_source", ""),
        "decision": dec_val,
        "family": fam_label,
        "familyName": fam_label,
        "familyCode": top_fam.family_id if top_fam else "NONE",
        "gradeHint": top_fam.grade_hint if top_fam else "",
        "compatibility": round(top_fam.compatibility, 4) if top_fam else 0.0,
        "compatibilityPct": round((top_fam.compatibility if top_fam else 0.0) * 100),
        "margin": round(single_pred.margin, 3),
        "reason": single_pred.reason,
        "caveats": list(single_pred.caveats),
        "checks": checks_list,
        "compositionBreakdown": checks_list,
        "topCandidate": spec_top_cand,
        "candidateComponents": spec_candidates,
        "componentDecision": comp_dec_str,
        "internalSourcePrediction": spec_isp,
        "indirectSourcePrediction": indirect_pred,
        "conflict": {
            "has_conflict": spec_conflict.has_conflict,
            "severity": spec_conflict.severity,
            "message": spec_conflict.message,
        },
    }


def _cri_historic_particle(spectra_list: List[Dict[str, float]], location: Optional[str], rules) -> Optional[Dict[str, Any]]:
    """CRI particle model block, or None when no model is built."""
    try:
        from rule_engine import historic_particle as HP

        model = HP.load_model()
        if not model.get("classes"):
            return None
        enabled = None
        fams = rules.overrides.get("families") or {}
        disabled = {f for f, s in fams.items() if s.get("enabled") is False}
        if disabled:
            enabled = [c for c in model["classes"] if c not in disabled]
        res = HP.predict_cri_particle(spectra_list, location, model=model, enabled_classes=enabled)
        res["model"] = model
        return res
    except Exception as err:  # the historic block is informational; never break a prediction
        logger.warning("CRI historic particle model failed: %s", err)
        return None


def _class_label(code: Optional[str]) -> str:
    from rule_engine.historic_particle import class_label

    return class_label(code) if code else "not available"


def _historic_block(res: Dict[str, Any]) -> Dict[str, Any]:
    names = res.get("components") or []
    return {
        "model": "cri_historic_particle_model",
        "decision": res.get("decision"),
        "familyCode": res.get("family_code"),
        "materialFamily": ("Non-injector material (external source)" if res.get("is_external")
                           else _class_label(res.get("family_code"))),
        "confidence": res.get("confidence", 0.0),
        "confidencePct": round(100 * (res.get("confidence") or 0.0)),
        "isExternal": bool(res.get("is_external")),
        "location": res.get("location"),
        "reason": res.get("reason", ""),
        "historicParticles": res.get("historic_particles", 0),
        "noDirectSourceShare": res.get("no_direct_source_share", 0.0),
        "alternatives": res.get("alternatives", []),
        "medianMetalBasis": res.get("median_metal_basis", {}),
        "candidateComponents": [{
            "name": c.get("display_name"), "component_id": c.get("component_id"),
            "share": c.get("share", 0.0), "historicSupport": c.get("historic_support", 0.0),
            "notes": c.get("basis", ""), "basis": c.get("basis", ""),
        } for c in names],
    }


def _particle_groups(n: int, spectra_details: Optional[List[Dict[str, Any]]]) -> "List[Tuple[str, List[int]]]":
    """Spectrum indices per particle (site). Reports describe one particle per site; without
    site information all spectra form one particle (the previous behaviour)."""
    groups: Dict[str, List[int]] = {}
    for i in range(n):
        det = (spectra_details[i] if spectra_details and i < len(spectra_details) else None) or {}
        groups.setdefault(str(det.get("site_name") or det.get("siteName") or "Particle 1"), []).append(i)
    return list(groups.items())


def _external_class_cri(block: Dict[str, Any], fallback: Optional[str]) -> Optional[str]:
    if block.get("isExternal"):
        return "EXTERNAL"
    if block.get("decision") in ("identified", "ambiguous") and block.get("familyCode") not in (None, "", "ABSTAIN"):
        return block["familyCode"]
    return fallback if fallback not in (None, "", "ABSTAIN", "UNKNOWN") else None


def _apply_external_sources(payload: Dict[str, Any], spectra_list, location) -> None:
    """Add ``externalSourcePrediction`` (probable external sources, e.g. HPP) to the headline and to
    every particle. Uses the material class of the headline / particle; never changes it."""
    try:
        from rule_engine import external_model as X
        from rule_engine.historic_labels import normalize_cri_location

        loc = normalize_cri_location(location) if location else "OTHER"
        head = payload.get("historicParticle") or {}
        payload["externalSourcePrediction"] = X.predict(
            "cri", spectra_list, _external_class_cri(head, payload.get("familyCode")), loc)
        for p in payload.get("particles") or []:
            idx = [i - 1 for i in p.get("spectrumIndices", [])]
            p["externalSourcePrediction"] = X.predict(
                "cri", [spectra_list[i] for i in idx if 0 <= i < len(spectra_list)], _external_class_cri(p, None), loc)
    except Exception as err:  # informational block; never break a prediction
        logger.warning("external source prediction failed: %s", err)


def _apply_cri_engine(payload: Dict[str, Any], rules, spectra_list, location, top_score, decision_val,
                      spectra_details: Optional[List[Dict[str, Any]]] = None) -> None:
    """Record the rule set / engine and apply the engine choice of C.6 (in place).

    The historic model is trained on analyst particles, so a report with several particles
    (sites) is predicted per particle; the particle with the most spectra is the headline and
    every particle is listed under ``particles``."""
    from services.rules.ruleset import cri_component_prior_weight
    from rule_engine.scoring import MIN_COMPATIBILITY

    payload["ruleSet"] = rules.meta()
    payload["predictionEngine"] = rules.engine_meta()
    if rules.engine == "rule_engine":
        return
    groups = _particle_groups(len(spectra_list), spectra_details)
    particle_results = []
    for site, idxs in groups:
        r = _cri_historic_particle([spectra_list[i] for i in idxs], location, rules)
        if not r:
            break
        particle_results.append((site, idxs, r))
    if not particle_results:
        payload["predictionEngine"]["note"] = "historic CRI model not built; rule engine used"
        return
    site, head_idxs, hp = max(particle_results, key=lambda t: len(t[1]))
    model = hp.pop("model")
    for _, _, r in particle_results:
        r.pop("model", None)
    payload["historicParticle"] = _historic_block(hp)
    spectrum_particle = {}
    if len(particle_results) > 1:
        payload["particles"] = []
        for p_idx, (s, idxs, r) in enumerate(particle_results, start=1):
            blk = _historic_block(r)
            payload["particles"].append({**blk, "particleIndex": p_idx, "siteName": s,
                                         "spectrumIndices": [i + 1 for i in idxs],
                                         "isHeadline": idxs is head_idxs})
            for i in idxs:
                spectrum_particle[i] = (p_idx, blk)
        payload["particleCount"] = len(particle_results)

    if rules.engine == "combined":
        from rule_engine import historic_particle as HP

        alpha = cri_component_prior_weight(rules)
        fam = top_score.family_id if (top_score and decision_val in ("identified", "ambiguous")) else hp.get("family_code")
        shares = HP.component_shares(model, fam, hp.get("location") or "OTHER") if fam not in (None, "ABSTAIN", "EXTERNAL") else {}
        cands = [dict(c) for c in payload.get("candidateComponents", [])]
        gated = [c for c in cands if (c.get("compatibility") or 0.0) >= MIN_COMPATIBILITY] or cands
        for c in gated:
            s = shares.get(c.get("component_id"), {})
            c["share"] = round(min(0.95, s.get("share", 0.0)), 3)
            c["historicSupport"] = s.get("support", 0.0)
            c["basis"] = ("historic analyst reports + fingerprint" if c["share"] > 0
                          else "fingerprint only (no historic cases)")
            c["_score"] = alpha * c["share"] + (1 - alpha) * (c.get("compatibility") or 0.0)
        gated.sort(key=lambda c: -c["_score"])
        for i, c in enumerate(gated):
            c.pop("_score", None)
            c["isTopMatch"] = i == 0
        payload["candidateComponents"] = gated
        payload["candidates"] = gated
        payload["topCandidate"] = gated[0] if gated else None
        if payload.get("component_prediction") and gated:
            payload["component_prediction"].update({
                "component": gated[0]["name"], "component_id": gated[0].get("component_id"),
                "compatibility": gated[0].get("compatibility", 0.0),
            })
        payload["predictionEngine"]["alpha"] = alpha
        return

    # historic_model: the particle model's answer is the headline unless it abstains
    if hp.get("decision") in ("identified", "ambiguous"):
        block = payload["historicParticle"]
        rule_by_id = {c.get("component_id"): c for c in payload.get("candidateComponents", [])}
        comps = [{
            # fingerprint fields of the rule-engine candidate (when the part has a fingerprint) keep the
            # API contract of candidateComponents; the historic fields below overlay them
            **{k: v for k, v in rule_by_id.get(c["component_id"], {}).items() if k not in ("isTopMatch",)},
            "id": f"cand-{str(c['component_id']).lower().replace('_', '-')}",
            "name": c["name"], "component_id": c["component_id"], "partNumber": c["component_id"],
            "category": "Historic analyst reports", "nominalAlloy": block["familyCode"],
            "confidence": round(100 * min(0.95, block["confidence"] * (c["share"] or 0.0) /
                                          max(1e-9, (block["candidateComponents"][0]["share"] or 1.0)))),
            "compatibility": round(min(0.95, block["confidence"] * (c["share"] or 0.0) /
                                       max(1e-9, (block["candidateComponents"][0]["share"] or 1.0))), 4),
            "sampleCount": c["historicSupport"], "fingerprintQuality": "HISTORIC",
            "decision": block["decision"],
            # fingerprint evidence comes from the rule-engine candidate when there is one
            "matchedElements": rule_by_id.get(c["component_id"], {}).get("matchedElements", []),
            "missingElements": rule_by_id.get(c["component_id"], {}).get("missingElements", []),
            "evidenceSufficiency": rule_by_id.get(c["component_id"], {}).get("evidenceSufficiency", 1.0),
            "elementDistances": rule_by_id.get(c["component_id"], {}).get("elementDistances", {}),
            "notes": c["notes"], "basis": c["basis"],
            "share": c["share"], "historicSupport": c["historicSupport"], "isTopMatch": i == 0,
        } for i, c in enumerate(block["candidateComponents"])]
        # fingerprint-only candidates the historic model did not list stay visible (low rank, share 0)
        listed = {c["component_id"] for c in comps}
        for rc in payload.get("candidateComponents", []):
            if rc.get("component_id") in listed or len(comps) >= len(block["candidateComponents"]) + 3:
                continue
            comps.append({**rc, "isTopMatch": False, "share": 0.0, "historicSupport": 0.0,
                          "basis": "fingerprint only (not in historic model ranking)"})
        payload["ruleEngine"] = {
            "decision": payload["decision"], "materialFamily": payload["materialFamily"],
            "familyCode": payload["familyCode"], "compatibility": payload["compatibility"],
            "candidateComponents": payload["candidateComponents"],
        }
        payload.update({
            "historicHeadline": True,
            "decision": block["decision"], "status": block["decision"],
            "familyCode": block["familyCode"], "materialFamily": block["materialFamily"],
            "compatibility": round(min(0.95, block["confidence"]), 4),
            "compatibilityPct": block["confidencePct"],
            "reason": block["reason"],
            "candidateComponents": comps, "candidates": comps,
            "topCandidate": comps[0] if comps else None,
        })
        for i, sp in enumerate(payload.get("perSpectrum", [])):
            p_idx, blk = spectrum_particle.get(i, (1, block))
            sp["particlePrediction"] = {"decision": blk["decision"], "materialFamily": blk["materialFamily"],
                                        "familyCode": blk["familyCode"], "particleIndex": p_idx}


def run_prediction(
    spectra: Optional[List[Dict[str, float]]] = None,
    composition: Optional[Dict[str, float]] = None,
    analysed_elements: Optional[List[str]] = None,
    source_type: str = "manual",
    source_filename: Optional[str] = None,
    declared_material: Optional[str] = None,
    chemistry: Optional[str] = None,
    surface_coating: Optional[str] = None,
    location: Optional[str] = None,
    spectra_details: Optional[List[Dict[str, Any]]] = None,
    report_metadata: Optional[Dict[str, Any]] = None,
    ruleset: Any = None,
) -> Dict[str, Any]:
    """
    Execute prediction for ALL individual spectra as well as pooled particle summary.
    Calculates per-spectrum Material Family, Component ranking, and ISP v2 Internal Source
    prediction for every spectrum, plus pooled statistics.

    ``ruleset``: None = the active CRI rule set (version 0 = shipped defaults),
    or an ``EffectiveRules`` / overrides dict. The result records it under
    ``ruleSet`` and ``predictionEngine``.
    """
    from services.rules.ruleset import (
        build_cri_kb, cri_component_thresholds, cri_component_tiers, cri_scoring_params, resolve,
    )

    start_time = time.perf_counter()
    rules = resolve("cri", ruleset)
    kb = get_kb() if rules.is_default else build_cri_kb(rules)
    if not kb:
        raise RuntimeError("Knowledge base is not loaded.")
    params = cri_scoring_params(rules)
    comp_min_compat, comp_min_margin = cri_component_thresholds(rules)

    # Normalize input spectra list
    spectra_list: List[Dict[str, float]] = []
    if spectra and len(spectra) > 0:
        spectra_list = [s for s in spectra if s]
    elif composition:
        spectra_list = [composition]

    if not spectra_list:
        raise ValueError("No spectral composition supplied for prediction.")

    # Derive combined elements if not provided
    if not analysed_elements:
        all_elem = set()
        for s in spectra_list:
            all_elem.update(s.keys())
        analysed_elements = sorted(list(all_elem))

    is_pooled = len(spectra_list) > 1

    # 1. Execute FULL prediction for EVERY individual spectrum
    per_spectrum_results: List[Dict[str, Any]] = []
    for idx, spec in enumerate(spectra_list):
        spec_meta = (
            spectra_details[idx]
            if spectra_details and idx < len(spectra_details)
            else None
        )
        full_spec_pred = predict_single_spectrum_full(
            spec=spec,
            spec_index=idx + 1,
            spec_meta=spec_meta,
            fallback_elements=analysed_elements,
            kb=kb,
            declared_material=declared_material,
            chemistry=chemistry,
            surface_coating=surface_coating,
            location=location,
            ruleset=rules,
        )
        per_spectrum_results.append(full_spec_pred)

    # 2. Execute pooled prediction for the primary site/particle
    if is_pooled:
        # If multiple sites with different column sets exist, pool spectra of the primary site
        primary_site = per_spectrum_results[0].get("siteName")
        same_site_Indices = [
            i for i, r in enumerate(per_spectrum_results)
            if r.get("siteName") == primary_site
        ]
        primary_spectra = [spectra_list[i] for i in same_site_Indices]
        primary_elements = per_spectrum_results[0].get("analysedElements") or analysed_elements

        prediction: Prediction = predict_particle(
            primary_spectra,
            analysed_elements=primary_elements,
            knowledge=kb,
            params=params,
        )
    else:
        prediction = predict_spectrum(
            spectra_list[0],
            analysed_elements=analysed_elements,
            knowledge=kb,
            params=params,
        )

    elapsed_s = round(time.perf_counter() - start_time, 4)
    decision_val = prediction.decision.value
    top_score = prediction.top

    all_families_mapped = get_all_families_mapped()
    top_family_mapped = None
    if top_score:
        for f in all_families_mapped:
            if f["code"] == top_score.family_id:
                top_family_mapped = f
                break

    if not top_family_mapped:
        top_family_mapped = all_families_mapped[0] if all_families_mapped else None

    # Calculate pooled average composition across spectra
    pooled_average: Dict[str, float] = {}
    for elem in analysed_elements:
        vals = [s[elem] for s in spectra_list if elem in s and s[elem] is not None]
        if vals:
            pooled_average[elem] = round(sum(vals) / len(vals), 2)

    # Base compatibility percentage - HONEST, NO ARTIFICIAL INFLATION
    comp_pct = round((top_score.compatibility if top_score else 0.0) * 100)

    # Normalise pooled average spectrum for component scoring
    norm_pooled = normalize_spectrum(pooled_average, analysed_elements=analysed_elements)

    # Determine candidate family IDs to scope component matching
    candidate_family_ids: List[str] = []
    if top_score and decision_val == Decision.IDENTIFIED.value:
        candidate_family_ids = [top_score.family_id]
    elif decision_val == Decision.AMBIGUOUS.value:
        candidate_family_ids = [f.family_id for f in prediction.families]
    else:
        # Fallback or unknown: consider all families
        candidate_family_ids = list(kb.families.keys())

    # Component-level matching against statistical fingerprints (internal injector sources only)
    raw_ranked_components = [
        c for c in rank_components(
            spectrum=norm_pooled,
            candidate_family_ids=candidate_family_ids,
            top_n=10,
            kb=kb,
            allowed_ids=cri_component_tiers(rules, candidate_family_ids),
        )
        if "hpp" not in c.display_name.lower()
    ]
    comp_decision_str, top_comp_score = decide_component(raw_ranked_components, comp_min_compat, comp_min_margin)

    candidates_list: List[Dict[str, Any]] = []
    for idx, cand in enumerate(raw_ranked_components):
        is_top = (idx == 0)
        formatted = format_candidate_component(
            cand=cand,
            family_id=top_score.family_id if top_score else "REF",
            grade_hint=top_score.grade_hint if top_score else "",
            is_top=is_top,
        )
        candidates_list.append(formatted)

    top_candidate = candidates_list[0] if candidates_list else None

    # Constraint checks from top family score
    checks_list = []
    if top_score:
        for chk in top_score.checks:
            checks_list.append(chk.to_dict())

    # Build caveats with multi-spectrum notes
    caveats_list = list(prediction.caveats)
    if is_pooled:
        caveats_list.insert(
            0,
            f"Multi-spectrum corroborated: {len(spectra_list)} spectra analyzed across report.",
        )

    # Conflict Detection: check declared material metadata against predicted family
    conflict_result = detect_conflict(
        declared_material=declared_material,
        prediction_family_id=top_score.family_id if top_score else None,
        prediction_family_label=top_score.label if top_score else None,
    )
    if conflict_result.has_conflict:
        caveats_list.append(f"MATERIAL CONFLICT: {conflict_result.message}")
        if conflict_result.severity == "critical" and decision_val == Decision.IDENTIFIED.value:
            # Flag decision state as conflict if declared material is strongly violated
            decision_val = Decision.CONFLICT.value

    # Warnings aggregation
    warnings_list: List[str] = []
    if decision_val == Decision.AMBIGUOUS.value:
        warnings_list.append("Ambiguous material family: separation is within measurement uncertainty.")
    elif decision_val == Decision.INSUFFICIENT_DATA.value:
        warnings_list.append("Insufficient data: too few alloy elements measured to establish identity.")
    elif decision_val == Decision.UNKNOWN.value:
        warnings_list.append("Unknown material: composition does not match any known reference family.")
    elif decision_val == Decision.CONFLICT.value:
        warnings_list.append(f"Material conflict: {conflict_result.message}")

    if top_candidate and top_candidate.get("fingerprintQuality") == "LOW":
        warnings_list.append(
            f"Component '{top_candidate['name']}' has limited reference data "
            f"({top_candidate.get('sampleCount', 0)} spectra); match should be reviewed."
        )

    # Evidence details
    evidence_data = {
        "matched_elements": [e for e in analysed_elements if pooled_average.get(e, 0) > 0],
        "analysed_elements": analysed_elements,
        "n_analysed_elements": len(analysed_elements),
        "alloy_signal_pct": norm_pooled.alloy_total,
        "contamination_fraction": norm_pooled.contamination_fraction,
        "coating_fraction": norm_pooled.coating_fraction,
    }

    # Unified Internal Source Prediction (ISP v2.0 - Validated Reference Engine)
    isp_result = None
    try:
        from isp.runtime import predict_internal_source_dict
        isp_result = predict_internal_source_dict(
            spectra_inputs=spectra_list,
            chemistry_raw=chemistry or declared_material,
            surface_coating_raw=surface_coating,
            location_raw=location,
        )
    except Exception as isp_err:
        print(f"Warning: ISP v2 engine error: {isp_err}")

    # Separate Indirect Material Source Rule Engine (Cleaning Area Reference)
    indirect_pooled_result = None
    try:
        from indirect_engine.engine import predict_indirect_particle
        indirect_pooled_result = predict_indirect_particle(spectra_list)
    except Exception as ind_err:
        print(f"Warning: Indirect Source Engine error: {ind_err}")

    # two analyses finishing in the same millisecond must not share an id
    hist_id = f"hist-{int(time.time() * 1000)}-{secrets.token_hex(3)}"
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    full_payload = {
        "analysisId": hist_id,
        "timestamp": now_str,
        "status": decision_val,
        "decision": decision_val,
        "materialFamily": top_score.label if top_score else "Unclassified Material",
        "familyCode": top_score.family_id if top_score else None,
        "gradeHint": top_score.grade_hint if top_score else None,
        "compatibility": top_score.compatibility if top_score else 0.0,
        "compatibilityPct": comp_pct,
        "margin": round(prediction.margin, 3),
        "reason": prediction.reason,
        "processingTime": f"{elapsed_s:.2f}s",
        "isPooled": is_pooled,
        "spectraCount": len(spectra_list),
        "allSpectra": spectra_list,
        "perSpectrum": per_spectrum_results,
        "pooledAverage": pooled_average,
        "topCandidate": top_candidate,
        "candidateComponents": candidates_list,
        "caveats": caveats_list,
        "checks": checks_list,
        "topFamily": top_family_mapped,
        "extractedComposition": pooled_average,
        "allFamiliesScored": [f.to_dict() for f in prediction.families],
        "material_family": {
            "id": top_score.family_id if top_score else None,
            "name": top_score.label if top_score else "Unclassified Material",
            "compatibility": round(top_score.compatibility, 4) if top_score else 0.0,
            "grade_hint": top_score.grade_hint if top_score else None,
        },
        "component_prediction": {
            "component": top_candidate["name"] if top_candidate else None,
            "component_id": top_candidate.get("component_id") if top_candidate else None,
            "compatibility": top_candidate.get("compatibility", 0.0) if top_candidate else 0.0,
            "fingerprint_quality": top_candidate.get("fingerprintQuality") if top_candidate else None,
            "sample_count": top_candidate.get("sampleCount", 0) if top_candidate else 0,
            "decision": comp_decision_str,
        } if top_candidate else None,
        "candidates": candidates_list,
        "evidence": evidence_data,
        "conflict": {
            "has_conflict": conflict_result.has_conflict,
            "severity": conflict_result.severity,
            "message": conflict_result.message,
            "declared_material": conflict_result.declared_material,
            "declared_family": conflict_result.declared_family,
        },
        "warnings": warnings_list,
        "internal_source_prediction": isp_result,
        "indirectSourcePrediction": indirect_pooled_result,
        "sourceFilename": source_filename or f"Manual Entry ({len(spectra_list)} spectra)",
        "reportMetadata": report_metadata or {},
    }

    _apply_cri_engine(full_payload, rules, spectra_list, location, top_score, decision_val, spectra_details)
    _apply_external_sources(full_payload, spectra_list, location)
    candidates_list = full_payload["candidateComponents"]
    top_candidate = full_payload["topCandidate"]

    # Persist full prediction to AnalysisHistory in SQLite database
    try:
        from database import init_db, get_connection
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute("PRAGMA table_info(analysis_history)")
            cols = {row[1] for row in cur.fetchall()}
            if "full_result_json" not in cols:
                cur.execute("ALTER TABLE analysis_history ADD COLUMN full_result_json TEXT")
                conn.commit()
            conn.close()
        except Exception:
            init_db()

        AnalysisHistory.objects.create(
            id=hist_id,
            timestamp=now_str,
            source_type=f"{source_type}_pooled" if is_pooled else source_type,
            filename=source_filename or f"Manual Entry ({len(spectra_list)} spectra)",
            composition_json=json.dumps(pooled_average),
            decision=full_payload["decision"] if full_payload.get("historicHeadline") else decision_val,
            material_family=(full_payload["materialFamily"] if full_payload.get("historicHeadline")
                             else (top_score.label if top_score else "Unknown")),
            grade_hint=top_score.grade_hint if top_score else "",
            compatibility=float(comp_pct),
            candidate_components_json=json.dumps(candidates_list),
            processing_time_s=elapsed_s,
            full_result_json=json.dumps(full_payload),
        )

        top_comp_str = f" -> Predicted Component: {top_candidate['name']}" if top_candidate else ""
        ind_top = (indirect_pooled_result or {}).get("topIndirectSource")
        ind_str = f" | Indirect Source: {ind_top['partName']}" if isinstance(ind_top, dict) and ind_top.get("partName") else ""
        log_event(
            user_name="Lab Operator",
            user_role="Snr. Metallurgist",
            action=f"Particle Microanalysis: {decision_val.upper()} {top_score.label if top_score else 'Unknown'}{top_comp_str}{ind_str} ({len(spectra_list)} spectra)",
            action_type="Calibration",
            entity_id=top_score.family_id if top_score else "None",
            details={
                "analysis_id": hist_id,
                "source": source_filename or "wt% input",
                "spectra_count": len(spectra_list),
                "is_pooled": is_pooled,
                "compatibility": f"{comp_pct}%",
                "top_candidate": top_candidate["name"] if top_candidate else None,
                "indirect_source": ind_top["partName"] if isinstance(ind_top, dict) else None,
                "candidates_count": len(candidates_list),
                "component_decision": comp_decision_str,
                "conflict": conflict_result.has_conflict,
                "rule_set_version": rules.version,
                "engine": rules.engine,
            },
            impact_type="positive" if decision_val == "identified" else "neutral",
        )
    except Exception as db_err:
        print(f"Warning: Failed to write analysis record to DB: {db_err}")

    return full_payload


