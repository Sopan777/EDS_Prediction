"""
crin_engine/scoring.py
======================
Deterministic Material Family First -> Compatible Component Ranking Second
prediction engine for CRIN (Customer Rejection Investigation and Notification)
direct injector components.

Implements the strict two-phase workflow:
  1. Material Family & Material Grade Prediction (explainable rule-based evaluation)
  2. Compatible Component Ranking (scoped to the identified material family)
  3. Indirect NaP Assembly Station Correlation
"""

import math
from typing import Dict, Any, List, Optional, Tuple

from crin_engine.reference_loader import (
    load_crin_components,
    load_crin_nap_stations,
    load_crin_material_families,
)
from crin_engine.material_families import (
    normalize_crin_spectrum,
    predict_crin_material_family,
    MaterialDecision,
    ALLOY_ELEMENTS,
    NON_ALLOY_ELEMENTS,
)


def score_crin_component(
    metal_basis: Dict[str, float],
    comp_data: Dict[str, Any],
    location_hint: Optional[str] = None,
    family_compatibility: float = 0.85,
) -> Dict[str, Any]:
    """
    Scores a single CRIN component against the normalized EDS spectrum.
    If the component has no empirical reference spectra (sample_count == 0),
    it is assigned a baseline family compatibility and clearly flagged as
    requiring empirical data.
    """
    cid = comp_data["component_id"]
    display_name = comp_data.get("display_name", cid)
    elem_stats = comp_data.get("elements", {})
    discriminators = set(comp_data.get("discriminator_elements", []))
    sample_count = comp_data.get("sample_count", 0)
    quality = comp_data.get("fingerprint_quality", "LOW")
    mat_grade = comp_data.get("material_grade", "")
    family_class = comp_data.get("family_class", "")

    # Handle components with 0 empirical spectra (registered for completeness)
    if sample_count == 0 or not elem_stats:
        base_compat = min(0.35, family_compatibility * 0.40)
        return {
            "component_id": cid,
            "display_name": display_name,
            "name": display_name,
            "material_body": comp_data.get("material_body", mat_grade),
            "material_grade": mat_grade,
            "family_class": family_class,
            "compatibility": round(base_compat, 3),
            "compatibility_pct": round(base_compat * 100),
            "confidence": round(base_compat * 100),
            "fingerprint_quality": "NO_DATA",
            "quality": "NO_DATA",
            "sample_count": 0,
            "data_sufficient": False,
            "discriminators": list(discriminators),
            "critical_notes": (
                f"INSUFFICIENT DATA: '{display_name}' is a registered direct injector component ({mat_grade}), "
                "but has 0 reference EDS spectra in the database. Requires empirical spectra for confident prediction."
            ),
            "z_scores": {},
            "matched_elements": [],
        }

    # Empirical element scoring
    z_scores = {}
    weighted_z_sum = 0.0
    weight_sum = 0.0
    matched_elements = []
    missing_expected = 0

    for el, stats in elem_stats.items():
        measured = metal_basis.get(el, 0.0)
        median = stats.get("median", 0.0)
        iqr = stats.get("iqr", 0.0)
        std = stats.get("std", 0.0)
        role = stats.get("role", "rare")

        # Element weighting
        if el in discriminators:
            w = 3.0
        elif role == "expected":
            w = 2.0
        elif role == "common":
            w = 1.0
        else:
            w = 0.3

        # De-emphasize bulk matrix Fe
        if el == "Fe":
            w = 0.5

        if measured > 0.01:
            matched_elements.append(el)
            denom = max(
                iqr if iqr > 0.05 else 0.0,
                std if std > 0.05 else 0.0,
                0.75,
                median * 0.12,
            )
            z = abs(measured - median) / denom
            z = min(4.0, z)
        else:
            if role == "expected" and median > 0.20:
                missing_expected += 1
                z = 2.5
            else:
                z = 0.0

        z_scores[el] = round(z, 2)
        weighted_z_sum += (z ** 2) * w
        weight_sum += w

    mean_weighted_z2 = weighted_z_sum / max(0.1, weight_sum)
    base_fit = math.exp(-0.25 * mean_weighted_z2)

    # Missing expected element penalty
    penalty = max(0.1, 1.0 - (0.15 * missing_expected))

    # Foreign element penalty
    foreign_penalty = 1.0
    for el, measured in metal_basis.items():
        if measured > 1.0 and el not in elem_stats:
            foreign_penalty -= 0.15
        elif (
            measured > 1.0
            and elem_stats.get(el, {}).get("role") == "rare"
            and elem_stats.get(el, {}).get("max", 0.0) < measured
        ):
            foreign_penalty -= 0.10
    foreign_penalty = max(0.2, foreign_penalty)

    compatibility = min(0.96, base_fit * penalty * foreign_penalty)

    # Adjust based on fingerprint quality
    if quality == "LOW":
        compatibility = min(0.55, compatibility)
    elif quality == "MEDIUM":
        compatibility = min(0.85, compatibility)

    # Location heuristic boost (e.g. Magnet Sleeve / Core / Valve piece near NB Seat)
    if location_hint:
        hint_lower = location_hint.lower()
        if "nb seat" in hint_lower or "nozzle" in hint_lower:
            if cid in ["MAGNET_SLEEVE", "VALVE_PIECE", "NOZZLE_NEEDLE", "NOZZLE_BODY"]:
                compatibility = min(0.98, compatibility * 1.06)
        elif "z hole" in hint_lower:
            if cid in ["DGV_BUSHING", "MAGNET_CORE", "VALVE_PIECE", "ARMATURE_PLATE"]:
                compatibility = min(0.98, compatibility * 1.06)
        elif "o ring" in hint_lower or "pressing" in hint_lower:
            if cid in ["O_RING", "PIN_O_RING", "MAGNET_SLEEVE"]:
                compatibility = min(0.98, compatibility * 1.06)

    compat_pct = round(compatibility * 100)

    notes = comp_data.get("critical_notes", "")
    if quality == "LOW" and not notes:
        notes = f"LOW QUALITY fingerprint: only {sample_count} reference spectra available."

    return {
        "component_id": cid,
        "display_name": display_name,
        "name": display_name,
        "material_body": comp_data.get("material_body", mat_grade),
        "material_grade": mat_grade,
        "family_class": family_class,
        "compatibility": round(compatibility, 3),
        "compatibility_pct": compat_pct,
        "confidence": compat_pct,
        "fingerprint_quality": quality,
        "quality": quality,
        "sample_count": sample_count,
        "data_sufficient": sample_count >= 5,
        "discriminators": list(discriminators),
        "critical_notes": notes,
        "z_scores": z_scores,
        "matched_elements": matched_elements,
    }


def predict_crin_spectrum(
    raw_values: Dict[str, float],
    location_hint: Optional[str] = None,
    families: Optional[Dict[str, Any]] = None,
    params: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Main prediction logic for a single CRIN EDS spectrum.
    Follows strictly:
      Phase 1: Predict Material Family & Material Grade First
      Phase 2: Rank Compatible Direct Injector Components Second
      Phase 3: Correlate NaP Production Area

    ``families``: material_families document with rule-set overrides applied
    in memory (default: shipped file). Components listed in a family's
    ``low_prior_components`` rank after every supported component and are
    marked "low prior (no historic support)". ``params`` is accepted for API
    symmetry with the particle model; the spectrum thresholds are fixed.
    """
    kb = load_crin_components()
    components = kb.get("components", {})
    low_prior: set = set()
    if families is not None:
        for f in families.get("families", {}).values():
            low_prior.update(f.get("low_prior_components", []))

    # =========================================================================
    # Phase 1: Predict Material Family & Material Grade First
    # =========================================================================
    mat_pred = predict_crin_material_family(raw_values, families=families)
    mat_decision = mat_pred["decision"]
    top_fam = mat_pred.get("top_family")
    cand_fams = mat_pred.get("candidate_families", [])
    metal_basis = mat_pred.get("metal_basis", {})
    clamped = mat_pred.get("clamped_raw", {})

    # If non-metallic (e.g. O-Ring, PTFE seal, plastic)
    if mat_pred.get("is_non_metallic", False):
        o_ring_comp = components.get("O_RING", {})
        cand_list = []
        for cid in ["O_RING", "PIN_O_RING", "MAGNET_GROUP_PLASTIC"]:
            if cid in components:
                c = components[cid]
                sc = score_crin_component(metal_basis, c, location_hint=location_hint, family_compatibility=0.92)
                cand_list.append(sc)

        cand_list.sort(key=lambda x: (x.get("data_sufficient", False), x["compatibility"]), reverse=True)
        top_comp = cand_list[0] if cand_list else {}

        nap_kb = load_crin_nap_stations()
        suggested_station = "Station 11.1 (Pressing Unit & Seal Ring Socket)"
        if location_hint and "vision" in location_hint.lower():
            suggested_station = "Visual Bench Assembly / Vision Tool Bench"

        return {
            "decision": "IDENTIFIED",
            "decision_code": "non_metallic",
            "material_family": top_fam["label"] if top_fam else "Polymer / Fluoroelastomer / Non-Metallic",
            "family": top_fam["label"] if top_fam else "Polymer / Fluoroelastomer / Non-Metallic",
            "familyName": top_fam["label"] if top_fam else "Polymer / Fluoroelastomer / Non-Metallic",
            "familyCode": top_fam["family_id"] if top_fam else "CRIN-F10",
            "material_grade": top_fam["grade_hint"] if top_fam else "FPM (Viton) / PTFE",
            "gradeHint": top_fam["grade_hint"] if top_fam else "FPM (Viton) / PTFE",
            "family_compatibility": 0.92,
            "family_compatibility_pct": 92,
            "primary_component": top_comp.get("display_name", "O-Ring (FPM Rubber)"),
            "component_id": top_comp.get("component_id", "O_RING"),
            "compatibility": top_comp.get("compatibility", 0.90),
            "compatibility_pct": top_comp.get("compatibility_pct", 90),
            "is_ambiguous": False,
            "ambiguous_note": "",
            "candidates": cand_list,
            "topCandidate": top_comp,
            "probable_nap_source": suggested_station,
            "metal_basis": metal_basis,
            "clamped_raw": clamped,
            "checks": top_fam.get("checks", []) if top_fam else [],
            "notes": "Non-metallic organic composition (high C/O, metal fraction < 20%). Identified as elastomer/polymer.",
        }

    # If insufficient metallic data or completely unknown
    if mat_decision == MaterialDecision.INSUFFICIENT_DATA.value:
        return {
            "decision": "INSUFFICIENT_DATA",
            "decision_code": "insufficient_data",
            "material_family": "Insufficient Metallic Signal",
            "family": "Insufficient Metallic Signal",
            "familyName": "Insufficient Metallic Signal",
            "familyCode": "UNKNOWN",
            "material_grade": "Unknown",
            "gradeHint": "Unknown",
            "family_compatibility": 0.0,
            "family_compatibility_pct": 0,
            "primary_component": "Unknown / Insufficient Data",
            "component_id": "UNKNOWN",
            "compatibility": 0.0,
            "compatibility_pct": 0,
            "is_ambiguous": False,
            "ambiguous_note": mat_pred.get("reason", "Too few metallic elements measured."),
            "candidates": [],
            "topCandidate": {},
            "probable_nap_source": "General Assembly Line / NaP Area",
            "metal_basis": metal_basis,
            "clamped_raw": clamped,
            "checks": [],
            "notes": mat_pred.get("reason", ""),
        }

    if mat_decision == MaterialDecision.UNKNOWN.value or not top_fam:
        return {
            "decision": "UNKNOWN",
            "decision_code": "unknown",
            "material_family": "Unclassified Alloy",
            "family": "Unclassified Alloy",
            "familyName": "Unclassified Alloy",
            "familyCode": "UNKNOWN",
            "material_grade": "Unknown",
            "gradeHint": "Unknown",
            "family_compatibility": 0.0,
            "family_compatibility_pct": 0,
            "primary_component": "Unknown Component",
            "component_id": "UNKNOWN",
            "compatibility": 0.0,
            "compatibility_pct": 0,
            "is_ambiguous": False,
            "ambiguous_note": mat_pred.get("reason", "Does not match known direct injector materials."),
            "candidates": [],
            "topCandidate": {},
            "probable_nap_source": "General Assembly Line / NaP Area",
            "metal_basis": metal_basis,
            "clamped_raw": clamped,
            "checks": top_fam.get("checks", []) if top_fam else [],
            "notes": mat_pred.get("reason", ""),
        }

    # =========================================================================
    # Phase 2: Rank Compatible Components Second (Scoped to Material Family)
    # =========================================================================
    # Determine the pool of candidate components based on the identified family
    # or candidate families if ambiguous
    candidate_cids = set()
    if mat_decision == MaterialDecision.IDENTIFIED.value:
        candidate_cids.update(top_fam.get("components", []))
    else:
        for f in cand_fams:
            candidate_cids.update(f.get("components", []))

    # If candidate pool is somehow empty, fall back to components sharing family_class
    if not candidate_cids:
        candidate_cids = {
            cid for cid, c in components.items()
            if c.get("family_class") == top_fam.get("label") or c.get("family_id") == top_fam.get("family_id")
        }

    # Score each component in the candidate pool
    scored_candidates = []
    fam_compat = top_fam.get("compatibility", 0.85)

    for cid in candidate_cids:
        if cid in components:
            cdata = components[cid]
            sc = score_crin_component(
                metal_basis=metal_basis,
                comp_data=cdata,
                location_hint=location_hint,
                family_compatibility=fam_compat,
            )
            scored_candidates.append(sc)

    # Sort candidates descending:
    # 1. Components with empirical data (data_sufficient) and highest compatibility
    # 2. Components without empirical data ranked by baseline compatibility
    # Historic component priors (written by training/validate_rules.py --apply):
    # fingerprint distance cannot separate parts made from the same steel, so
    # the analysts' co-listing history is blended in. Absent => shipped ordering.
    fam_doc = ((families if families is not None else load_crin_material_families()).get("families", {})
               .get(top_fam.get("family_id"), {}))
    priors = fam_doc.get("component_priors") or {}
    if priors:
        low_prior.update(fam_doc.get("low_prior_components", []))
        top_prior = max(priors.values()) or 1.0
        for sc in scored_candidates:
            share = priors.get(sc.get("component_id"), 0.0) / top_prior
            sc["prior_share"] = round(share, 3)
            sc["_blend"] = 0.5 * sc.get("compatibility", 0.0) + 0.5 * share
            sc["basis"] = ("historic analyst reports + fingerprint" if share > 0
                           else sc.get("basis") or "fingerprint only (no historic cases)")
        scored_candidates.sort(
            key=lambda x: (0 if x.get("component_id") in low_prior else 1, x["_blend"]), reverse=True)
        for sc in scored_candidates:
            sc.pop("_blend", None)
            if sc.get("component_id") in low_prior:
                sc["basis"] = "low prior (no historic support)"
    elif low_prior:
        # rule-set tiers: every supported component before the low-prior tier
        for sc in scored_candidates:
            if sc.get("component_id") in low_prior:
                sc["basis"] = "low prior (no historic support)"
        scored_candidates.sort(
            key=lambda x: (
                0 if x.get("component_id") in low_prior else 1,
                1 if x.get("data_sufficient", False) else 0,
                x.get("compatibility", 0.0),
                x.get("sample_count", 0),
            ),
            reverse=True,
        )
    if not priors and not low_prior:
        scored_candidates.sort(
            key=lambda x: (
                1 if x.get("data_sufficient", False) else 0,
                x.get("compatibility", 0.0),
                x.get("sample_count", 0),
            ),
            reverse=True,
        )

    top_comp = scored_candidates[0] if scored_candidates else {}
    runner_up = scored_candidates[1] if len(scored_candidates) > 1 else None

    # Handle known metallurgical overlap:
    # Magnet Sleeve vs Armature Plate (both 16MnCrS5 under CRIN-F4)
    is_ambiguous = (mat_decision == MaterialDecision.AMBIGUOUS.value)
    ambiguous_note = ""

    if runner_up:
        margin = top_comp.get("compatibility", 0) - runner_up.get("compatibility", 0)
        pair = {top_comp.get("component_id"), runner_up.get("component_id")}
        if pair == {"MAGNET_SLEEVE", "ARMATURE_PLATE"} and margin < 0.15:
            is_ambiguous = True
            ambiguous_note = (
                "Metallurgical overlap: Both components share 16MnCrS5 case-hardening steel. "
                "Particle location (Z Hole vs Magnet Area) will determine probable primary source."
            )
        elif pair == {"MAGNET_SLEEVE", "MAGNET_CORE"}:
            has_sleeve_location = bool(
                location_hint
                and any(w in location_hint.lower() for w in ["o ring", "pressing", "sleeve"])
            )
            if has_sleeve_location:
                is_ambiguous = False
                ambiguous_note = ""
            else:
                is_ambiguous = True
                ambiguous_note = (
                    "Metallurgical overlap: Magnet Sleeve and Magnet Core both share 16MnCr5 steel. "
                    "Particle location (Magnet Small O-Ring / Sleeve vs Core) helps pinpoint primary source."
                )
        elif (
            margin < 0.05
            and top_comp.get("compatibility", 0) >= 0.40
            and (
                top_comp.get("fingerprint_quality") == runner_up.get("fingerprint_quality")
                or runner_up.get("data_sufficient", False)
            )
        ):
            is_ambiguous = True
            ambiguous_note = f"Close compatibility match between {top_comp.get('display_name')} and {runner_up.get('display_name')}."

    if is_ambiguous:
        overall_decision = "AMBIGUOUS"
    elif top_comp.get("compatibility", 0) >= 0.60:
        overall_decision = "IDENTIFIED"
    elif top_comp.get("compatibility", 0) >= 0.35:
        overall_decision = "AMBIGUOUS"
    else:
        overall_decision = "INSUFFICIENT_DATA"

    # =========================================================================
    # Phase 3: Correlate NaP Production Station
    # =========================================================================
    suggested_station = "General Assembly Line / NaP Area"
    if location_hint:
        loc = location_hint.lower()
        if "z hole" in loc:
            suggested_station = "Station 111 (Electric AH & Tightness Checking) / Station 10 (Inlet Assembly)"
        elif "nb seat" in loc or "nozzle" in loc:
            suggested_station = "Station 20.1 / 10.1 (Body Holding Position & Assembly WPC)"
        elif "pressing" in loc or "o ring" in loc:
            suggested_station = "Station 11.1 (Pressing Unit & Seal Ring Socket)"
        elif "vision" in loc or "bench" in loc:
            suggested_station = "Visual Bench Assembly / Vision Tool Bench"

    # Format return dictionary with complete contract parity
    return {
        "decision": overall_decision,
        "decision_code": overall_decision.lower(),
        "material_family": top_fam.get("label", "Unknown"),
        "family": top_fam.get("label", "Unknown"),
        "familyName": top_fam.get("label", "Unknown"),
        "familyCode": top_fam.get("family_id", "CRIN"),
        "material_grade": top_fam.get("grade_hint", ""),
        "gradeHint": top_fam.get("grade_hint", ""),
        "family_compatibility": top_fam.get("compatibility", 0.0),
        "family_compatibility_pct": top_fam.get("compatibility_pct", 0),
        "primary_component": top_comp.get("display_name", "Unknown"),
        "component_id": top_comp.get("component_id", "UNKNOWN"),
        "compatibility": top_comp.get("compatibility", 0.0),
        "compatibility_pct": top_comp.get("compatibility_pct", 0),
        "is_ambiguous": is_ambiguous,
        "ambiguous_note": ambiguous_note,
        "probable_nap_source": suggested_station,
        "candidates": scored_candidates[:6],
        "topCandidate": top_comp,
        "metal_basis": metal_basis,
        "clamped_raw": clamped,
        "checks": top_fam.get("checks", []),
        "notes": (
            f"Phase 1: Identified {top_fam.get('label')} ({top_fam.get('grade_hint')}) via elemental bands. "
            f"Phase 2: Ranked {top_comp.get('display_name')} as primary compatible component."
        ),
    }
