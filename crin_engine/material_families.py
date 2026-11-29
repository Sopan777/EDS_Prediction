"""
crin_engine/material_families.py
================================
Explainable, rule-based Material Family and Material Grade prediction engine
for CRIN (Customer Rejection Investigation and Notification) direct injector components.

Implements the strict Phase 1 of the CRIN prediction pipeline:
  Phase 1: Spectrum Normalization & Material Family / Grade Prediction
  Phase 2: Compatible Direct Injector Component Ranking (scoped to the material family)

Architecture mirrors the CRI rule engine:
  - Three-state feasibility: FEASIBLE, CONTRADICTED, UNEVALUABLE
  - Metal-basis normalization (excluding C, O, N, F, Ca, K, Na, Cl, Mg, Br, Rb, Ta)
  - Hard constraint checking for required elements and forbidden foreign elements
  - Element band tolerances and ratio gates
  - Explainable checks log for analyst transparency
"""

import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Any, List, Optional, Tuple

from crin_engine.reference_loader import load_crin_material_families

# Elements excluded from the metallic alloy normalization basis
NON_ALLOY_ELEMENTS = {
    "C", "O", "N", "F", "Ca", "K", "Na", "Cl", "Mg", "Br", "Rb", "Ta"
}

ALLOY_ELEMENTS = [
    "Fe", "Cr", "Mn", "Ni", "Mo", "Cu", "Sn", "Zn", "Si", "Al", "V", "W", "P", "S", "Ti", "Co", "Pb", "Au"
]

# Foreign element threshold: presence above 2.0 wt% metal-basis of an element
# not in the family's specification constitutes a metallurgical contradiction.
FOREIGN_ELEMENT_MAX_PCT = 2.0

# Minimum alloy signal: if total alloy elements < 8.0 wt% in raw spectrum,
# it is non-metallic or insufficient alloy signal.
MIN_ALLOY_SIGNAL_PCT = 8.0


class Verdict(str, Enum):
    FEASIBLE = "feasible"
    UNEVALUABLE = "unevaluable"
    CONTRADICTED = "contradicted"


class MaterialDecision(str, Enum):
    IDENTIFIED = "identified"
    AMBIGUOUS = "ambiguous"
    UNKNOWN = "unknown"
    INSUFFICIENT_DATA = "insufficient_data"


@dataclass
class FamilyCheck:
    kind: str  # band | required | foreign | ratio
    element: str
    passed: bool
    detail: str
    z: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        d = {
            "kind": self.kind,
            "element": self.element,
            "passed": self.passed,
            "detail": self.detail,
        }
        if self.z is not None:
            d["z"] = round(self.z, 2)
        return d


@dataclass
class FamilyScore:
    family_id: str
    label: str
    grade_hint: str
    verdict: Verdict
    compatibility: float = 0.0
    compatibility_pct: int = 0
    checks: List[FamilyCheck] = field(default_factory=list)
    blocking: List[str] = field(default_factory=list)
    components: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "family_id": self.family_id,
            "label": self.label,
            "grade_hint": self.grade_hint,
            "verdict": self.verdict.value,
            "compatibility": round(self.compatibility, 4),
            "compatibility_pct": self.compatibility_pct,
            "blocking": self.blocking,
            "components": self.components,
            "checks": [c.to_dict() for c in self.checks],
        }


def is_non_metallic_spectrum(clamped: Dict[str, float], metal_fraction: float) -> bool:
    """Detects polymer / non-metallic / rubber spectra (high C/O or F)."""
    c_val = clamped.get("C", 0.0)
    o_val = clamped.get("O", 0.0)
    fe_val = clamped.get("Fe", 0.0)
    f_val = clamped.get("F", 0.0)
    return (
        (metal_fraction < 0.20 and (c_val + o_val) > 40.0)
        or ((c_val + o_val) > 60.0 and fe_val < 15.0)
        or (f_val > 10.0 and fe_val < 5.0)
    )


def normalize_crin_spectrum(
    raw_values: Dict[str, float]
) -> Tuple[Dict[str, float], float, Dict[str, float]]:
    """
    Clamps negative values, computes metal-basis normalized composition (wt%),
    and calculates total metal fraction.
    Returns: (metal_basis, metal_fraction, clamped_raw)
    """
    clamped = {
        k.strip().capitalize() if len(k.strip()) <= 2 else k.strip(): max(0.0, float(v))
        for k, v in raw_values.items()
        if float(v) > -5.0 and k not in ("Total", "In stats.", "Spectrum", "spectrum")
    }

    total_raw = sum(clamped.values())
    alloy_sum = sum(v for k, v in clamped.items() if k not in NON_ALLOY_ELEMENTS)
    metal_fraction = (alloy_sum / total_raw) if total_raw > 0 else 0.0

    if alloy_sum <= 0.01:
        return clamped, 0.0, clamped

    metal_basis = {}
    for el in ALLOY_ELEMENTS:
        val = clamped.get(el, 0.0)
        metal_basis[el] = round((val / alloy_sum) * 100.0, 4)

    return metal_basis, metal_fraction, clamped



def score_crin_material_family(
    metal_basis: Dict[str, float],
    clamped_raw: Dict[str, float],
    family_def: Dict[str, Any],
) -> FamilyScore:
    """
    Scores a single CRIN Material Family against the normalized spectrum
    using explainable metallurgical rules, element bands, and ratio gates.
    """
    fid = family_def["family_id"]
    label = family_def["label"]
    grade_hint = family_def.get("grade_hint", "")
    bands = family_def.get("element_bands", {})
    foreign = set(family_def.get("foreign_elements", []))
    components = family_def.get("components", [])
    ratios = family_def.get("ratios", [])
    discriminators = set(family_def.get("discriminators", []))

    checks: List[FamilyCheck] = []
    blocking: List[str] = []
    z_squared_sum = 0.0
    weight_sum = 0.0
    matched_required = 0
    total_required = 0

    # 1. Foreign element rejection: check if unexpected elements exceed threshold
    for f_el in foreign:
        m_val = metal_basis.get(f_el, 0.0)
        if m_val > FOREIGN_ELEMENT_MAX_PCT:
            msg = f"Foreign element {f_el}={m_val:.2f}% exceeds {FOREIGN_ELEMENT_MAX_PCT}% threshold for {label}"
            checks.append(FamilyCheck(kind="foreign", element=f_el, passed=False, detail=msg, z=5.0))
            blocking.append(msg)
        elif m_val > 0.05:
            checks.append(FamilyCheck(kind="foreign", element=f_el, passed=True, detail=f"Trace {f_el}={m_val:.2f}% tolerated"))

    # 2. Element band checks & required element verification
    for el, bdata in bands.items():
        is_req = bdata.get("required", False)
        b_min = bdata.get("min", 0.0)
        b_max = bdata.get("max", 100.0)
        b_mean = bdata.get("mean", (b_min + b_max) / 2.0)
        measured = metal_basis.get(el, 0.0)

        if is_req:
            total_required += 1

        w = 2.0 if is_req else 1.0
        if el in discriminators:
            w *= 2.0
        if el == "Fe":
            w = 0.6  # Fe matrix down-weighted so alloy discriminators dominate

        if measured <= 0.01:
            if is_req and b_min > 0.3:
                msg = f"Required element {el} absent in spectrum (expected {b_min}-{b_max}%)"
                checks.append(FamilyCheck(kind="required", element=el, passed=False, detail=msg, z=4.0))
                blocking.append(msg)
                z_squared_sum += (4.0 ** 2) * w
                weight_sum += w
            else:
                checks.append(FamilyCheck(kind="band", element=el, passed=True, detail=f"Optional element {el} absent (0%)", z=0.0))
            continue

        matched_required += 1 if is_req else 0

        # Check inside or outside band
        span = max(0.2, (b_max - b_min))
        if b_min <= measured <= b_max:
            # Within band
            z = abs(measured - b_mean) / span
            checks.append(FamilyCheck(
                kind="band",
                element=el,
                passed=True,
                detail=f"{el}={measured:.2f}% inside band [{b_min}-{b_max}%]",
                z=z,
            ))
        else:
            # Outside band
            dist = (b_min - measured) if measured < b_min else (measured - b_max)
            z = min(5.0, 1.0 + (dist / max(0.1, span / 2.0)))
            passed = z <= 2.5
            msg = f"{el}={measured:.2f}% outside band [{b_min}-{b_max}%] (dist={dist:.2f}%)"
            checks.append(FamilyCheck(kind="band", element=el, passed=passed, detail=msg, z=z))
            if z >= 3.5 or (el in discriminators and dist > 0.05):
                blocking.append(msg)

        z_squared_sum += (z ** 2) * w
        weight_sum += w

    # 3. Ratio gates
    for r in ratios:
        num_el = r.get("num")
        den_el = r.get("den")
        r_min = r.get("min", 0.0)
        r_max = r.get("max", 999.0)
        num_v = metal_basis.get(num_el, 0.0)
        den_v = metal_basis.get(den_el, 0.0)
        if den_v > 0.1:
            ratio_val = num_v / den_v
            if r_min <= ratio_val <= r_max:
                checks.append(FamilyCheck(
                    kind="ratio",
                    element=f"{num_el}/{den_el}",
                    passed=True,
                    detail=f"{num_el}/{den_el}={ratio_val:.2f} satisfies [{r_min}-{r_max}]",
                    z=0.0,
                ))
            else:
                msg = f"{num_el}/{den_el}={ratio_val:.2f} violates ratio [{r_min}-{r_max}]"
                checks.append(FamilyCheck(
                    kind="ratio",
                    element=f"{num_el}/{den_el}",
                    passed=False,
                    detail=msg,
                    z=3.0,
                ))
                blocking.append(msg)
                z_squared_sum += 9.0 * 2.0
                weight_sum += 2.0

    # 4. Determine Verdict & Fit Compatibility
    mean_z2 = z_squared_sum / max(0.1, weight_sum)
    base_fit = math.exp(-0.40 * mean_z2)

    # Required element sufficiency
    evidence = (matched_required / max(1, total_required)) if total_required > 0 else 1.0

    # Blocking penalty
    if blocking:
        verdict = Verdict.CONTRADICTED
        blocking_penalty = max(0.05, 1.0 - (0.35 * len(blocking)))
        compat = min(0.35, base_fit * evidence * blocking_penalty)
    else:
        verdict = Verdict.FEASIBLE
        compat = min(0.96, base_fit * evidence)

    compat_pct = round(compat * 100)

    return FamilyScore(
        family_id=fid,
        label=label,
        grade_hint=grade_hint,
        verdict=verdict,
        compatibility=compat,
        compatibility_pct=compat_pct,
        checks=checks,
        blocking=blocking,
        components=components,
    )


def predict_crin_material_family(
    raw_values: Dict[str, float],
    families: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Executes Phase 1 of the CRIN prediction pipeline:
    Identifies the Material Family and Material Grade Hint with explainable rule evaluation.

    ``families`` is a material_families document with rule-set overrides
    applied in memory (services/rules/ruleset.build_crin_families); default is
    the shipped file.
    """
    metal_basis, metal_fraction, clamped = normalize_crin_spectrum(raw_values)
    is_non_metallic = is_non_metallic_spectrum(clamped, metal_fraction)
    fam_kb = families if families is not None else load_crin_material_families()
    all_fams = fam_kb.get("families", {})

    # 1. Non-Metallic Branch (Polymer / Fluoroelastomer / Non-Metallic)
    if is_non_metallic and families is not None and "CRIN-F10" not in all_fams:
        return {
            "decision": MaterialDecision.UNKNOWN.value,
            "top_family": None,
            "candidate_families": [],
            "margin": 0.0,
            "is_non_metallic": False,
            "metal_basis": metal_basis,
            "metal_fraction": metal_fraction,
            "clamped_raw": clamped,
            "reason": "Non-metallic composition, but family CRIN-F10 is disabled by the active rule set.",
        }
    if is_non_metallic:
        f10 = all_fams.get("CRIN-F10", {
            "family_id": "CRIN-F10",
            "label": "Polymer / Fluoroelastomer / Non-Metallic",
            "grade_hint": "FPM (Viton) / PTFE / Engineering Plastic",
            "components": ["O_RING", "PIN_O_RING", "MAGNET_GROUP_PLASTIC"],
        })
        score_obj = FamilyScore(
            family_id="CRIN-F10",
            label=f10.get("label", "Polymer / Fluoroelastomer / Non-Metallic"),
            grade_hint=f10.get("grade_hint", "FPM (Viton) / PTFE"),
            verdict=Verdict.FEASIBLE,
            compatibility=0.92,
            compatibility_pct=92,
            checks=[
                FamilyCheck(
                    kind="band",
                    element="C+O",
                    passed=True,
                    detail=f"High organic/polymer fraction: C+O={clamped.get('C', 0)+clamped.get('O', 0):.1f}%, metal fraction={metal_fraction*100:.1f}%",
                    z=0.0,
                )
            ],
            components=f10.get("components", []),
        )
        return {
            "decision": MaterialDecision.IDENTIFIED.value,
            "top_family": score_obj.to_dict(),
            "candidate_families": [score_obj.to_dict()],
            "margin": 0.50,
            "is_non_metallic": True,
            "metal_basis": metal_basis,
            "metal_fraction": metal_fraction,
            "clamped_raw": clamped,
            "reason": "Non-metallic organic composition (high C/O, metal fraction < 20%). Identified as Polymer / Fluoroelastomer (FPM/PTFE).",
        }

    # 2. Check for Insufficient Alloy Signal
    alloy_sum = sum(v for k, v in clamped.items() if k not in NON_ALLOY_ELEMENTS)
    if alloy_sum < MIN_ALLOY_SIGNAL_PCT:
        return {
            "decision": MaterialDecision.INSUFFICIENT_DATA.value,
            "top_family": None,
            "candidate_families": [],
            "margin": 0.0,
            "is_non_metallic": False,
            "metal_basis": metal_basis,
            "metal_fraction": metal_fraction,
            "clamped_raw": clamped,
            "reason": f"Insufficient metallic signal (total alloy wt% = {alloy_sum:.2f}% < {MIN_ALLOY_SIGNAL_PCT}%). Cannot determine material family reliably.",
        }

    # 3. Score all metallic families
    scores: List[FamilyScore] = []
    for fid, fdef in all_fams.items():
        if fid in ("CRIN-F10", "CRIN-F11"):
            continue  # F10 is non-metallic, F11 is compound assemblies
        sc = score_crin_material_family(metal_basis, clamped, fdef)
        scores.append(sc)

    # Sort descending by compatibility
    scores.sort(key=lambda s: s.compatibility, reverse=True)

    feasible = [s for s in scores if s.verdict == Verdict.FEASIBLE]
    if not feasible:
        # All contradicted -> UNKNOWN
        return {
            "decision": MaterialDecision.UNKNOWN.value,
            "top_family": scores[0].to_dict() if scores else None,
            "candidate_families": [s.to_dict() for s in scores[:3]],
            "margin": 0.0,
            "is_non_metallic": False,
            "metal_basis": metal_basis,
            "metal_fraction": metal_fraction,
            "clamped_raw": clamped,
            "reason": "Composition contradicts all known direct injector material specifications. Unknown material.",
        }

    top = feasible[0]
    runner_up = feasible[1] if len(feasible) > 1 else None
    margin = (top.compatibility - runner_up.compatibility) if runner_up else top.compatibility

    # Metallurgical tie-breaker:
    # 16MnCr5 (CRIN-F4) vs ETG 100 (CRIN-F1c) vs Bearing Steel (CRIN-F2)
    # If Cr is present > 0.8% and Mn > 0.8%, CRIN-F4 (Cr-Mn) is metallurgically distinct from CRIN-F2 (Mn low).
    cr_val = metal_basis.get("Cr", 0.0)
    mn_val = metal_basis.get("Mn", 0.0)
    if top.family_id == "CRIN-F2" and mn_val > 0.9:
        f4_score = next((s for s in feasible if s.family_id == "CRIN-F4"), None)
        if f4_score and (top.compatibility - f4_score.compatibility) < 0.15:
            # Re-prioritize F4 due to high Mn
            top, f4_score = f4_score, top
            margin = top.compatibility - f4_score.compatibility

    # Decision thresholding
    if top.compatibility >= 0.65 and margin >= 0.10:
        decision = MaterialDecision.IDENTIFIED.value
        reason = f"Identified as {top.label} ({top.grade_hint}) based on validated elemental composition and ratio gates."
    elif top.compatibility >= 0.35:
        decision = MaterialDecision.AMBIGUOUS.value
        runner_str = f" and {runner_up.label}" if runner_up else ""
        reason = f"Composition is ambiguous between {top.label}{runner_str} (close metallurgical compatibility)."
    else:
        decision = MaterialDecision.UNKNOWN.value
        reason = "Fit below minimum compatibility threshold. Unknown material specification."

    return {
        "decision": decision,
        "top_family": top.to_dict(),
        "candidate_families": [s.to_dict() for s in feasible[:4]],
        "margin": round(margin, 4),
        "is_non_metallic": False,
        "metal_basis": metal_basis,
        "metal_fraction": metal_fraction,
        "clamped_raw": clamped,
        "reason": reason,
    }
