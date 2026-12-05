"""
services/crin/engine.py
=======================
Orchestration layer for CRIN particle analysis, multi-spectrum aggregation,
NaP indirect source mapping, and database persistence in crin_lab.db.
Provides full contract parity with services/prediction/engine.py so that
results.js, analyzer.js, and history pages render identically.
"""

import json
import time
import uuid
from collections import OrderedDict
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional

from apps.crin.models import CRINAnalysisHistory
from crin_engine.scoring import predict_crin_spectrum
from crin_engine.particle import predict_crin_particle


def _group_spectra_by_particle(
    spectra: List[Dict[str, Any]], spectra_details: List[Dict[str, Any]]
) -> "OrderedDict[str, List[int]]":
    """Group spectrum indices by particle (site). Reports describe one particle
    per 'Site of Interest'; without site information all spectra form one particle."""
    groups: "OrderedDict[str, List[int]]" = OrderedDict()
    for idx in range(len(spectra)):
        det = spectra_details[idx] if idx < len(spectra_details) else {}
        key = str(det.get("site_name") or "Particle 1")
        groups.setdefault(key, []).append(idx)
    return groups


def _external_sources(values, pp: Dict[str, Any], location_hint) -> Dict[str, Any]:
    """Probable external sources (e.g. HPP, high-pressure connector) for one particle, from the
    historic CRIN labels; uses the particle's material class (rule_engine/external_model.py)."""
    try:
        from crin_engine.historic_labels import normalize_location
        from rule_engine import external_model as X

        cls = pp.get("class") if pp.get("decision") != "insufficient_data" else None
        loc = normalize_location(location_hint) if location_hint else "UNKNOWN"
        return X.predict("crin", values, cls, loc)
    except Exception as err:  # informational block; never break a prediction
        import logging
        logging.getLogger(__name__).warning("external source prediction failed: %s", err)
        return {"available": False, "sources": [], "noExternalShare": 0.0, "basis": "not available"}


def _particle_component_candidates(pp: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Map particle-model components to the candidateComponents contract used by the UI."""
    conf = pp.get("confidence", 0.0) or 0.0
    out = []
    for c in pp.get("components", []):
        pct = round(100 * conf * c.get("share", 0.0) / max(1e-9, pp["components"][0].get("share", 1.0)))
        out.append({
            "name": c.get("display_name"),
            "component_id": c.get("component_id"),
            "confidence": pct,
            "compatibility": round(pct / 100.0, 3),
            "compatibilityPct": pct,
            "gradeHint": pp.get("grade", ""),
            "fingerprintQuality": "HISTORIC" if c.get("historic_support", 0) > 0 else "NO_DATA",
            "dataSufficient": c.get("historic_support", 0) >= 3,
            "sampleCount": c.get("historic_support", 0),
            "notes": c.get("basis", ""),
            "basis": c.get("basis"),
        })
    return out


def predict_single_crin_spectrum_full(
    spec: Dict[str, Any],
    spec_index: int = 1,
    meta: Optional[Dict[str, Any]] = None,
    location_hint: Optional[str] = None,
    ruleset: Any = None,
) -> Dict[str, Any]:
    """
    Predict a single spectrum under the CRIN rule engine, returning a full
    dictionary matching the contract expected by results.js.

    ``ruleset``: None = active CRIN rule set; overrides are applied in memory.
    """
    from services.rules.ruleset import build_crin_families, resolve

    rules = resolve("crin", ruleset)
    families = None if rules.is_default or not rules.overrides.get("families") else build_crin_families(rules)
    meta = meta or {}
    clean_vals: Dict[str, float] = {}
    raw_vals = spec.get("values", spec)
    for k, v in raw_vals.items():
        if k in ("Total", "In stats.", "Spectrum", "spectrum"):
            continue
        try:
            clean_vals[str(k).strip().capitalize() if len(str(k).strip()) <= 2 else str(k).strip()] = float(v)
        except (ValueError, TypeError):
            continue

    sp_pred = predict_crin_spectrum(clean_vals, location_hint=location_hint, families=families)
    compat = sp_pred.get("compatibility", 0.0)
    compat_pct = sp_pred.get("compatibility_pct", round(compat * 100))
    is_ambiguous = sp_pred.get("is_ambiguous", False)
    dec_val = sp_pred.get("decision", "IDENTIFIED").lower()

    candidates = sp_pred.get("candidates", [])
    top_cand = sp_pred.get("topCandidate", (candidates[0] if candidates else {}))
    suggested_nap = sp_pred.get("probable_nap_source", "General NaP Area")

    label = meta.get("label") or f"Site #{meta.get('site_name', '1')} — Spectrum {spec_index}"
    site_name = meta.get("site_name") or f"Site {meta.get('page', 1)}"

    mat_family = sp_pred.get("material_family") or sp_pred.get("family", "Unknown")
    mat_code = sp_pred.get("familyCode", "CRIN")
    mat_grade = sp_pred.get("material_grade") or sp_pred.get("gradeHint", "")
    primary_comp = sp_pred.get("primary_component", "Unknown")
    comp_id = sp_pred.get("component_id", "UNKNOWN")
    fam_compat = sp_pred.get("family_compatibility", compat)
    fam_compat_pct = sp_pred.get("family_compatibility_pct", compat_pct)

    return {
        "index": spec_index,
        "spectrumIndex": spec_index,
        "spectrumId": str(meta.get("spectrum_id", spec_index)),
        "label": label,
        "siteName": site_name,
        "tableName": meta.get("table_name") or "CRIN EDS Spectrum Table",
        "page": meta.get("page", 1),
        "analysedElements": list(clean_vals.keys()),
        "values": clean_vals,
        "composition": clean_vals,
        "rawTableValues": clean_vals,
        "metalBasisComposition": sp_pred.get("metal_basis", clean_vals),
        "alloyTotalPct": round(sum(clean_vals.values()), 2),
        "chemistryMeta": meta.get("chemistry", ""),
        "surfaceCoatingMeta": meta.get("surface_coating", ""),
        "length_um": meta.get("length_um", ""),
        "width_um": meta.get("width_um", ""),
        "particleDetails": meta.get("particle_details", {}),
        "probableInjectorSource": meta.get("probable_injector_source", ""),
        "probableIndirectSource": meta.get("probable_indirect_source", ""),
        "probableExternalSource": meta.get("probable_external_source", ""),
        "decision": dec_val,
        "family": mat_family,
        "familyName": mat_family,
        "familyCode": mat_code,
        "materialFamily": mat_family,
        "materialGrade": mat_grade,
        "gradeHint": mat_grade,
        "compatibility": fam_compat,
        "compatibilityPct": fam_compat_pct,
        "margin": 0.15,
        "reason": sp_pred.get("notes") or f"Phase 1: {mat_family} ({mat_grade}). Phase 2: {primary_comp}.",
        "caveats": [sp_pred.get("ambiguous_note")] if is_ambiguous else [],
        "checks": sp_pred.get("checks", []),
        "primary_component": primary_comp,
        "component_id": comp_id,
        "topCandidate": {
            "name": top_cand.get("name") or top_cand.get("display_name") or primary_comp,
            "component_id": top_cand.get("component_id") or comp_id,
            "confidence": top_cand.get("compatibility_pct", compat_pct),
            "compatibility": top_cand.get("compatibility", compat),
            "compatibilityPct": top_cand.get("compatibility_pct", compat_pct),
            "gradeHint": top_cand.get("material_grade") or mat_grade,
            "fingerprintQuality": top_cand.get("fingerprint_quality", "LOW"),
            "dataSufficient": top_cand.get("data_sufficient", False),
            "sampleCount": top_cand.get("sample_count", 0),
            "notes": top_cand.get("critical_notes", ""),
        },
        "candidateComponents": [
            {
                "name": c.get("name") or c.get("display_name"),
                "component_id": c.get("component_id"),
                "confidence": c.get("compatibility_pct", round(c.get("compatibility", 0) * 100)),
                "compatibility": c.get("compatibility", 0),
                "compatibilityPct": c.get("compatibility_pct", round(c.get("compatibility", 0) * 100)),
                "gradeHint": c.get("material_grade", ""),
                "fingerprintQuality": c.get("fingerprint_quality", "LOW"),
                "dataSufficient": c.get("data_sufficient", False),
                "sampleCount": c.get("sample_count", 0),
                "notes": c.get("critical_notes", ""),
                **({"basis": c["basis"]} if c.get("basis") else {}),
            }
            for c in candidates
        ],
        "componentDecision": dec_val,
        "internalSourcePrediction": {
            "status": dec_val,
            "primaryComponent": primary_comp,
            "confidence": compat_pct,
            "candidates": candidates,
        },
        "indirectSourcePrediction": {
            "decision": "identified",
            "indirectFamily": "NaP Assembly Area",
            "statusLabel": suggested_nap,
            "topIndirectSource": {
                "partName": suggested_nap,
                "material": "NaP Station",
                "location": location_hint,
                "compatibilityPct": compat_pct,
                "withinToleranceElements": [],
            },
            "candidates": [
                {
                    "partName": suggested_nap,
                    "material": "NaP Station",
                    "compatibilityPct": compat_pct,
                }
            ],
        },
        "conflict": {
            "has_conflict": is_ambiguous,
            "severity": "warning" if is_ambiguous else "none",
            "message": sp_pred.get("ambiguous_note", ""),
        },
    }


def run_crin_prediction(
    spectra: List[Dict[str, Any]],
    declared_material: Optional[str] = None,
    case_info: Optional[Dict[str, Any]] = None,
    filename: Optional[str] = None,
    source_type: str = "file",
    file_metadata: Optional[Dict[str, Any]] = None,
    ruleset: Any = None,
) -> Dict[str, Any]:
    """
    Main entry point for evaluating one or multiple spectra from a CRIN investigation.
    Returns a result payload with 100% parity with CRI results.

    ``ruleset``: None = active CRIN rule set. Engines:
    ``combined`` (shipped default) particle-model headline with a rule-engine
    headline when the particle model abstains; ``historic_model`` particle
    headline even when it abstains; ``rule_engine`` spectrum-level headline,
    particles shown as information.
    """
    from services.rules.ruleset import crin_particle_params, resolve

    rules = resolve("crin", ruleset)
    pparams = crin_particle_params(rules)
    start_time = time.time()
    case_info = case_info or {}
    file_metadata = file_metadata or {}
    rep_meta = file_metadata.get("report_metadata", {})

    location_hint = (
        case_info.get("particle_location")
        or case_info.get("location")
        or rep_meta.get("location")
        or file_metadata.get("location")
        or ""
    )
    case_ref = (
        case_info.get("case_reference")
        or case_info.get("case_ref")
        or rep_meta.get("report_no")
        or rep_meta.get("complaint_no")
        or (Path(filename).stem if filename else "CRIN-AUTO")
    )
    injector_model = (
        case_info.get("injector_model")
        or rep_meta.get("injector_no")
        or "Common Rail Injector"
    )

    per_spectrum_results = []
    component_votes: Dict[str, float] = {}
    total_compat = 0.0

    spectra_details = file_metadata.get("spectra_details", [])

    for idx, sp in enumerate(spectra):
        det_meta = spectra_details[idx] if idx < len(spectra_details) else {}
        sp_full = predict_single_crin_spectrum_full(
            spec=sp,
            spec_index=idx + 1,
            meta=det_meta,
            location_hint=location_hint,
            ruleset=rules,
        )
        per_spectrum_results.append(sp_full)

        cid = sp_full.get("familyCode", "UNKNOWN")
        compat = sp_full.get("compatibility", 0.0)
        total_compat += compat
        component_votes[cid] = component_votes.get(cid, 0.0) + compat

    # Determine aggregated top candidate (spectrum-level rule engine)
    if component_votes:
        top_cid = max(component_votes, key=component_votes.get)
        top_spec = next(
            (s for s in per_spectrum_results if s.get("familyCode") == top_cid),
            per_spectrum_results[0],
        )
    else:
        top_spec = per_spectrum_results[0] if per_spectrum_results else {}

    avg_compat = total_compat / max(1, len(per_spectrum_results))

    # Particle-level prediction learned from historic analyst reports.
    # All spectra of one particle are pooled; this is the headline result.
    particles = []
    for p_idx, (site, idxs) in enumerate(_group_spectra_by_particle(spectra, spectra_details).items(), start=1):
        vals = [per_spectrum_results[i]["values"] for i in idxs]
        pp = predict_crin_particle(vals, location_hint=location_hint, params=pparams)
        if not pp.get("model_available"):
            particles = []
            break
        pp_out = {
            "externalSourcePrediction": _external_sources(vals, pp, location_hint),
            "particleIndex": p_idx,
            "siteName": site,
            "spectrumIndices": [i + 1 for i in idxs],
            "decision": pp["decision"],
            "materialClass": pp.get("class"),
            "familyCode": pp.get("family_code"),
            "materialFamily": pp.get("label"),
            "gradeHint": pp.get("grade", ""),
            "confidence": pp.get("confidence", 0.0),
            "confidencePct": round(100 * (pp.get("confidence", 0.0) or 0.0)),
            "isExternal": pp.get("is_external", False),
            "alternatives": pp.get("alternatives", []),
            "candidateComponents": _particle_component_candidates(pp),
            "reason": pp.get("reason", ""),
            "historicParticles": pp.get("historic_particles", 0),
            "medianMetalBasis": pp.get("median_metal_basis", {}),
        }
        particles.append(pp_out)
        for i in idxs:
            per_spectrum_results[i]["particlePrediction"] = {
                "particleIndex": p_idx, "decision": pp["decision"],
                "materialFamily": pp.get("label"), "familyCode": pp.get("family_code"),
            }
    headline = max(particles, key=lambda p: len(p["spectrumIndices"])) if particles else None
    if rules.engine == "rule_engine":
        headline = None  # particles are still computed and shown as information
    elif rules.engine == "combined" and headline and headline["decision"] in ("unknown", "insufficient_data"):
        # The historic model abstains: keep the rule-engine headline and
        # expose the particle analysis alongside it.
        headline = None
    elapsed = round(time.time() - start_time, 3)
    rec_id = f"crin_{uuid.uuid4().hex[:12]}"
    timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    full_payload = {
        "analysisId": rec_id,
        "id": rec_id,
        "module": "crin",
        "timestamp": timestamp_str,
        "filename": filename or "CRIN Report",
        "reportName": filename or "CRIN Report",
        "declaredMaterial": declared_material or rep_meta.get("declared_material") or "",
        "case_reference": case_ref,
        "injector_model": injector_model,
        "particle_location": location_hint,
        "location": location_hint,
        "length_um": case_info.get("length_um"),
        "width_um": case_info.get("width_um"),
        "thickness_um": case_info.get("thickness_um"),
        "sourceType": source_type,
        "totalSpectraCount": len(per_spectrum_results),
        "spectraCount": len(per_spectrum_results),
        "decision": top_spec.get("decision", "identified"),
        "overallDecision": top_spec.get("decision", "identified"),
        "materialFamily": top_spec.get("materialFamily") or top_spec.get("family", "Unknown"),
        "familyName": top_spec.get("materialFamily") or top_spec.get("family", "Unknown"),
        "family": top_spec.get("primary_component") or top_spec.get("materialFamily", "Unknown"),
        "familyCode": top_spec.get("familyCode", "UNKNOWN"),
        "gradeHint": top_spec.get("gradeHint", ""),
        "primary_component": top_spec.get("primary_component") or top_spec.get("topCandidate", {}).get("name", "Unknown"),
        "compatibility": round(avg_compat, 4),
        "compatibilityPct": round(avg_compat * 100),
        "topCandidate": top_spec.get("topCandidate", {}),
        "candidateComponents": top_spec.get("candidateComponents", []),
        "indirectSourcePrediction": top_spec.get("indirectSourcePrediction", {}),
        "perSpectrum": per_spectrum_results,
        "allSpectra": [s.get("values", s.get("composition", s)) for s in spectra],
        "extractedComposition": (
            per_spectrum_results[0].get("composition", {}) if per_spectrum_results else {}
        ),
        "reportMetadata": rep_meta,
        "processingTime": f"{elapsed:.3f}s",
        "processing_time_s": elapsed,
        "status": "ok",
    }

    full_payload["ruleSet"] = rules.meta()
    full_payload["predictionEngine"] = rules.engine_meta()

    if particles and not headline:
        full_payload.update({
            "predictionModel": ("rule_engine (historic model abstained)" if rules.engine != "rule_engine"
                                else "rule_engine (selected in rule settings)"),
            "particles": particles,
            "particleCount": len(particles),
            # the headline IS the rule engine here; exposed under the same key
            # as on the particle-headline path so the UI shows it either way
            "ruleEngine": {
                "decision": full_payload["decision"],
                "materialFamily": full_payload["materialFamily"],
                "familyCode": full_payload["familyCode"],
                "primary_component": full_payload["primary_component"],
                "candidateComponents": full_payload["candidateComponents"],
            },
        })
    if headline:
        # Keep the spectrum-level rule-engine summary for transparency
        full_payload["ruleEngine"] = {
            "decision": full_payload["decision"],
            "materialFamily": full_payload["materialFamily"],
            "familyCode": full_payload["familyCode"],
            "primary_component": full_payload["primary_component"],
            "candidateComponents": full_payload["candidateComponents"],
        }
        cands = headline["candidateComponents"]
        top = cands[0] if cands else {}
        if headline["isExternal"]:
            primary = "Not an injector material (external source)"
        elif top:
            primary = top["name"]
        else:
            primary = "Unknown"
        full_payload.update({
            "predictionModel": "historic_particle_model",
            "particles": particles,
            "particleCount": len(particles),
            "decision": headline["decision"],
            "overallDecision": headline["decision"],
            "materialFamily": headline["materialFamily"],
            "familyName": headline["materialFamily"],
            "family": primary,
            "familyCode": headline["familyCode"],
            "gradeHint": headline["gradeHint"],
            "primary_component": primary,
            "compatibility": headline["confidence"],
            "compatibilityPct": headline["confidencePct"],
            "topCandidate": top,
            "candidateComponents": cands,
            "reason": headline["reason"],
            "isExternal": headline["isExternal"],
            "externalSourcePrediction": headline.get("externalSourcePrediction"),
        })

    if particles and not full_payload.get("externalSourcePrediction"):
        biggest = max(particles, key=lambda p: len(p["spectrumIndices"]))
        full_payload["externalSourcePrediction"] = biggest.get("externalSourcePrediction")

    # Persist to crin_lab.db (isolated)
    try:
        primary_comp_name = full_payload.get("primary_component") or "Unknown"
        mat_fam_name = full_payload.get("materialFamily") or "Unknown"
        CRINAnalysisHistory.objects.using("crin").create(
            id=rec_id,
            timestamp=timestamp_str,
            source_type=source_type,
            filename=filename,
            case_reference=case_ref,
            injector_model=injector_model,
            particle_location=location_hint,
            length_um=case_info.get("length_um"),
            width_um=case_info.get("width_um"),
            thickness_um=case_info.get("thickness_um"),
            decision=full_payload.get("decision", "identified"),
            primary_component=primary_comp_name,
            material_body=mat_fam_name,
            material_grade=full_payload.get("gradeHint", ""),
            compatibility=full_payload.get("compatibility", avg_compat),
            probable_nap_source=(
                top_spec.get("indirectSourcePrediction", {})
                .get("topIndirectSource", {})
                .get("partName")
            ),
            composition_json=json.dumps(
                spectra[0].get("values", spectra[0]) if spectra else {}
            ),
            candidate_components_json=json.dumps(full_payload.get("candidateComponents", [])),
            full_result_json=json.dumps(full_payload),
            processing_time_s=elapsed,
        )
    except Exception as e:
        print(f"Error persisting CRIN analysis history: {e}")

    return full_payload
