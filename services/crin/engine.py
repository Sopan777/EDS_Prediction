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
from datetime import datetime
from typing import List, Dict, Any, Optional

from apps.crin.models import CRINAnalysisHistory
from crin_engine.scoring import predict_crin_spectrum
from services.audit.terminal_logger import ANSI


def predict_single_crin_spectrum_full(
    spec: Dict[str, Any],
    spec_index: int = 1,
    meta: Optional[Dict[str, Any]] = None,
    location_hint: Optional[str] = None
) -> Dict[str, Any]:
    """
    Predict a single spectrum under the CRIN rule engine, returning a full
    dictionary matching the contract expected by results.js.
    """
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

    sp_pred = predict_crin_spectrum(clean_vals, location_hint=location_hint)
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
) -> Dict[str, Any]:
    """
    Main entry point for evaluating one or multiple spectra from a CRIN investigation.
    Returns a result payload with 100% parity with CRI results.
    """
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
        )
        per_spectrum_results.append(sp_full)

        cid = sp_full.get("familyCode", "UNKNOWN")
        compat = sp_full.get("compatibility", 0.0)
        total_compat += compat
        component_votes[cid] = component_votes.get(cid, 0.0) + compat

    # Determine aggregated top candidate
    if component_votes:
        top_cid = max(component_votes, key=component_votes.get)
        top_spec = next(
            (s for s in per_spectrum_results if s.get("familyCode") == top_cid),
            per_spectrum_results[0],
        )
    else:
        top_spec = per_spectrum_results[0] if per_spectrum_results else {}

    avg_compat = total_compat / max(1, len(per_spectrum_results))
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

    # Persist to crin_lab.db (isolated)
    try:
        primary_comp_name = top_spec.get("primary_component") or top_spec.get("topCandidate", {}).get("name", "Unknown")
        mat_fam_name = top_spec.get("materialFamily") or top_spec.get("family", "Unknown")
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
            decision=top_spec.get("decision", "identified"),
            primary_component=primary_comp_name,
            material_body=mat_fam_name,
            material_grade=top_spec.get("gradeHint", ""),
            compatibility=avg_compat,
            probable_nap_source=(
                top_spec.get("indirectSourcePrediction", {})
                .get("topIndirectSource", {})
                .get("partName")
            ),
            composition_json=json.dumps(
                spectra[0].get("values", spectra[0]) if spectra else {}
            ),
            candidate_components_json=json.dumps(top_spec.get("candidateComponents", [])),
            full_result_json=json.dumps(full_payload),
            processing_time_s=elapsed,
        )
        print(
            f"{ANSI.BOLD}{ANSI.CYAN}[CRIN PREDICTION]{ANSI.RESET} Case {case_ref} -> "
            f"{ANSI.GREEN}{top_spec.get('family')}{ANSI.RESET} ({round(avg_compat*100)}%) | "
            f"NaP: {ANSI.YELLOW}{top_spec.get('indirectSourcePrediction', {}).get('topIndirectSource', {}).get('partName')}{ANSI.RESET}"
        )
    except Exception as e:
        print(f"Error persisting CRIN analysis history: {e}")

    return full_payload
