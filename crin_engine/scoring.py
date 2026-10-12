"""
crin_engine/scoring.py
======================
Deterministic component scoring and prediction engine for CRIN
(Customer Rejection Investigation and Notification) direct injector components.
"""

import math
from typing import Dict, Any, List, Optional, Tuple
from crin_engine.reference_loader import load_crin_components, load_crin_nap_stations

NON_ALLOY_ELEMENTS = {"C", "O", "N", "F", "Ca", "K", "Na", "Cl", "Mg", "Br", "Rb", "Ta"}
ALLOY_ELEMENTS = ["Fe", "Cr", "Mn", "Ni", "Mo", "Cu", "Sn", "Zn", "Si", "Al", "V", "W", "P", "S", "Ti"]

def normalize_crin_spectrum(raw_values: Dict[str, float]) -> Tuple[Dict[str, float], float, Dict[str, float]]:
    """
    Clamps negative values to 0.0, calculates metal-basis normalized wt%,
    and checks total metal fraction.
    """
    clamped = {k: max(0.0, float(v)) for k, v in raw_values.items() if float(v) > -5.0}
    
    total_raw = sum(clamped.values())
    alloy_sum = sum(v for k, v in clamped.items() if k not in NON_ALLOY_ELEMENTS)
    
    if alloy_sum <= 0.01:
        # Non-metallic spectrum
        return clamped, 0.0, clamped

    metal_basis = {}
    for el in ALLOY_ELEMENTS:
        val = clamped.get(el, 0.0)
        metal_basis[el] = (val / alloy_sum) * 100.0

    metal_fraction = alloy_sum / total_raw if total_raw > 0 else 0.0
    return metal_basis, metal_fraction, clamped


def score_crin_component(
    metal_basis: Dict[str, float],
    comp_data: Dict[str, Any],
    location_hint: Optional[str] = None
) -> Dict[str, Any]:
    """
    Scores a normalized EDS spectrum against a single CRIN component fingerprint.
    """
    cid = comp_data["component_id"]
    elem_stats = comp_data.get("elements", {})
    discriminators = set(comp_data.get("discriminator_elements", []))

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
            denom = iqr if iqr > 0.05 else (std if std > 0.05 else max(0.1, median * 0.1))
            z = abs(measured - median) / denom
            z = min(5.0, z)  # cap z score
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
    base_fit = math.exp(-0.35 * mean_weighted_z2)

    # Missing expected element penalty
    penalty = max(0.1, 1.0 - (0.15 * missing_expected))
    
    # Check for foreign high-concentration elements not expected
    foreign_penalty = 1.0
    for el, measured in metal_basis.items():
        if measured > 1.0 and el not in elem_stats:
            foreign_penalty -= 0.15
        elif measured > 1.0 and elem_stats.get(el, {}).get("role") == "rare" and elem_stats.get(el, {}).get("max", 0.0) < measured:
            foreign_penalty -= 0.10
    foreign_penalty = max(0.2, foreign_penalty)

    compatibility = min(0.98, base_fit * penalty * foreign_penalty)

    # Quality adjustment
    quality = comp_data.get("fingerprint_quality", "LOW")
    if quality == "LOW":
        compatibility = min(0.70, compatibility)

    # Location heuristic boost (e.g. Magnet Sleeve / Core / Valve piece near NB Seat)
    if location_hint:
        hint_lower = location_hint.lower()
        if "nb seat" in hint_lower or "nozzle" in hint_lower:
            if cid in ["MAGNET_SLEEVE", "VALVE_PIECE", "NOZZLE_NEEDLE"]:
                compatibility = min(0.98, compatibility * 1.05)
        elif "z hole" in hint_lower:
            if cid in ["DGV_BUSHING", "MAGNET_CORE", "VALVE_PIECE"]:
                compatibility = min(0.98, compatibility * 1.05)
        elif "o ring" in hint_lower:
            if cid in ["O_RING", "MAGNET_CORE", "MAGNET_SLEEVE"]:
                compatibility = min(0.98, compatibility * 1.05)

    return {
        "component_id": cid,
        "display_name": comp_data["display_name"],
        "material_body": comp_data["material_body"],
        "material_grade": comp_data["material_grade"],
        "family_class": comp_data["family_class"],
        "compatibility": round(compatibility, 3),
        "fingerprint_quality": quality,
        "sample_count": comp_data.get("sample_count", 0),
        "discriminators": list(discriminators),
        "critical_notes": comp_data.get("critical_notes", ""),
        "z_scores": z_scores,
        "matched_elements": matched_elements
    }


def predict_crin_spectrum(
    raw_values: Dict[str, float],
    location_hint: Optional[str] = None
) -> Dict[str, Any]:
    """
    Main prediction logic for a single CRIN EDS spectrum.
    """
    kb = load_crin_components()
    components = kb.get("components", {})

    metal_basis, metal_fraction, clamped = normalize_crin_spectrum(raw_values)

    # 1. Non-metallic / Polymer detection (e.g. O-Ring)
    if metal_fraction < 0.20 or (clamped.get("C", 0.0) + clamped.get("O", 0.0) > 60.0 and clamped.get("Fe", 0.0) < 15.0):
        o_ring_comp = components.get("O_RING", {})
        return {
            "decision": "IDENTIFIED",
            "decision_code": "NON_METALLIC",
            "primary_component": o_ring_comp.get("display_name", "O-Ring"),
            "component_id": "O_RING",
            "material_body": "FPM (N28GW13)",
            "material_grade": "Fluorocarbon Rubber (FPM)",
            "family_class": "Polymer / Rubber",
            "compatibility": 0.90,
            "confidence_label": "High (Polymer/Elastomer Signature)",
            "is_ambiguous": False,
            "candidates": [{
                "component_id": "O_RING",
                "display_name": "O-Ring (FPM Rubber)",
                "material_grade": "FPM (N28GW13)",
                "compatibility": 0.90
            }],
            "metal_basis": metal_basis,
            "clamped_raw": clamped,
            "notes": "Low alloy metal fraction (<20%). High carbon/oxygen content indicative of O-Ring elastomer."
        }

    # 2. Score all metallic injector components
    scored_list = []
    for cid, cdata in components.items():
        if cid == "O_RING":
            continue
        sc = score_crin_component(metal_basis, cdata, location_hint=location_hint)
        scored_list.append(sc)

    scored_list.sort(key=lambda x: x["compatibility"], reverse=True)

    if not scored_list:
        return {
            "decision": "UNKNOWN",
            "decision_code": "UNKNOWN",
            "primary_component": "Unknown",
            "compatibility": 0.0,
            "candidates": []
        }

    top = scored_list[0]
    runner_up = scored_list[1] if len(scored_list) > 1 else None

    # 3. Handle known ambiguity: Magnet Sleeve vs Armature Plate (both 16MnCrS5)
    is_ambiguous = False
    ambiguous_note = ""
    if runner_up:
        margin = top["compatibility"] - runner_up["compatibility"]
        pair = {top["component_id"], runner_up["component_id"]}
        if pair == {"MAGNET_SLEEVE", "ARMATURE_PLATE"} and margin < 0.15:
            is_ambiguous = True
            ambiguous_note = "Metallurgical overlap: Both components share 16MnCrS5 steel. Particle location will determine probable primary source."
        elif margin < 0.05 and top["compatibility"] >= 0.40:
            is_ambiguous = True
            ambiguous_note = f"Close compatibility match between {top['display_name']} and {runner_up['display_name']}."

    # Decision mapping
    if top["compatibility"] >= 0.65:
        decision = "AMBIGUOUS" if is_ambiguous else "IDENTIFIED"
    elif top["compatibility"] >= 0.40:
        decision = "AMBIGUOUS"
    else:
        decision = "INSUFFICIENT_DATA"

    # Map candidate components
    candidates = []
    for c in scored_list[:5]:
        candidates.append({
            "component_id": c["component_id"],
            "name": c["display_name"],
            "display_name": c["display_name"],
            "material_body": c["material_body"],
            "material_grade": c["material_grade"],
            "family_class": c["family_class"],
            "compatibility": c["compatibility"],
            "compatibility_pct": round(c["compatibility"] * 100),
            "quality": c["fingerprint_quality"],
            "discriminators": c["discriminators"]
        })

    # Predict NaP Production Station
    nap_kb = load_crin_nap_stations()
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

    return {
        "decision": decision,
        "decision_code": decision.lower(),
        "primary_component": top["display_name"],
        "component_id": top["component_id"],
        "material_body": top["material_body"],
        "material_grade": top["material_grade"],
        "family_class": top["family_class"],
        "compatibility": top["compatibility"],
        "compatibility_pct": round(top["compatibility"] * 100),
        "is_ambiguous": is_ambiguous,
        "ambiguous_note": ambiguous_note,
        "probable_nap_source": suggested_station,
        "candidates": candidates,
        "topCandidate": candidates[0],
        "metal_basis": metal_basis,
        "clamped_raw": clamped
    }
