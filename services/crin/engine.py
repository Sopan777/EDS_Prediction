"""
services/crin/engine.py
=======================
Orchestration layer for CRIN particle analysis, multi-spectrum aggregation,
NaP indirect source mapping, and database persistence in crin_lab.db.
"""

import json
import time
import uuid
from datetime import datetime
from typing import List, Dict, Any, Optional

from apps.crin.models import CRINAnalysisHistory
from crin_engine.scoring import predict_crin_spectrum
from services.audit.terminal_logger import ANSI

def run_crin_prediction(
    spectra: List[Dict[str, Any]],
    case_info: Optional[Dict[str, Any]] = None,
    filename: Optional[str] = None,
    source_type: str = "file"
) -> Dict[str, Any]:
    """
    Main entry point for evaluating one or multiple spectra from a CRIN investigation.
    """
    start_time = time.time()
    case_info = case_info or {}
    location_hint = case_info.get("particle_location") or case_info.get("location") or ""
    case_ref = case_info.get("case_reference") or case_info.get("case_ref") or "CRIN-AUTO"
    injector_model = case_info.get("injector_model") or "CRI/CRIN Injector"

    per_spectrum_results = []
    component_votes = {}
    total_compat = 0.0

    for idx, sp in enumerate(spectra):
        vals = sp.get("values", sp)
        # Clean numeric
        clean_vals = {}
        for k, v in vals.items():
            try:
                clean_vals[str(k).strip()] = float(v)
            except (ValueError, TypeError):
                continue

        sp_pred = predict_crin_spectrum(clean_vals, location_hint=location_hint)
        sp_pred["siteIndex"] = idx + 1
        sp_pred["spectrumNumber"] = sp.get("spectrum_id", idx + 1)
        sp_pred["siteLabel"] = sp.get("site", f"Site #{idx + 1}")
        per_spectrum_results.append(sp_pred)

        cid = sp_pred.get("component_id", "UNKNOWN")
        compat = sp_pred.get("compatibility", 0.0)
        total_compat += compat
        component_votes[cid] = component_votes.get(cid, 0.0) + compat

    # Determine aggregated top candidate
    if component_votes:
        top_cid = max(component_votes, key=component_votes.get)
        top_spec = next((s for s in per_spectrum_results if s.get("component_id") == top_cid), per_spectrum_results[0])
    else:
        top_spec = per_spectrum_results[0] if per_spectrum_results else {}

    avg_compat = total_compat / max(1, len(per_spectrum_results))
    elapsed = round(time.time() - start_time, 3)
    rec_id = f"crin_{uuid.uuid4().hex[:12]}"
    timestamp_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    full_payload = {
        "id": rec_id,
        "module": "crin",
        "timestamp": timestamp_str,
        "case_reference": case_ref,
        "injector_model": injector_model,
        "particle_location": location_hint,
        "length_um": case_info.get("length_um"),
        "width_um": case_info.get("width_um"),
        "thickness_um": case_info.get("thickness_um"),
        "filename": filename,
        "spectraCount": len(per_spectrum_results),
        "decision": top_spec.get("decision", "IDENTIFIED"),
        "primary_component": top_spec.get("primary_component", "Unknown"),
        "component_id": top_spec.get("component_id"),
        "material_body": top_spec.get("material_body"),
        "material_grade": top_spec.get("material_grade"),
        "family_class": top_spec.get("family_class"),
        "compatibility": round(avg_compat, 3),
        "compatibility_pct": round(avg_compat * 100),
        "is_ambiguous": top_spec.get("is_ambiguous", False),
        "ambiguous_note": top_spec.get("ambiguous_note", ""),
        "probable_nap_source": top_spec.get("probable_nap_source", "General Assembly Line / NaP Area"),
        "topCandidate": top_spec.get("topCandidate", {}),
        "candidateComponents": top_spec.get("candidates", []),
        "perSpectrum": per_spectrum_results,
        "processing_time_s": elapsed
    }

    # Persist to crin_lab.db (isolated)
    try:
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
            decision=top_spec.get("decision", "IDENTIFIED"),
            primary_component=top_spec.get("primary_component"),
            material_body=top_spec.get("material_body"),
            material_grade=top_spec.get("material_grade"),
            compatibility=avg_compat,
            probable_nap_source=top_spec.get("probable_nap_source"),
            composition_json=json.dumps(spectra[0].get("values", spectra[0]) if spectra else {}),
            candidate_components_json=json.dumps(top_spec.get("candidates", [])),
            full_result_json=json.dumps(full_payload),
            processing_time_s=elapsed
        )
        print(f"{ANSI.BOLD}{ANSI.CYAN}[CRIN PREDICTION]{ANSI.RESET} Case {case_ref} -> {ANSI.GREEN}{top_spec.get('primary_component')}{ANSI.RESET} ({round(avg_compat*100)}%) | NaP: {ANSI.YELLOW}{top_spec.get('probable_nap_source')}{ANSI.RESET}")
    except Exception as e:
        print(f"Error persisting CRIN analysis history: {e}")

    return full_payload
