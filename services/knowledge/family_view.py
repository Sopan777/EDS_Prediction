"""
services/knowledge/family_view.py
=================================
One shape for a material family on the CRI and the CRIN Knowledge Base page, so both sites
render the same markup (templates/partials/kb_families.html).

The Knowledge Base shows the rules the engine uses now: the shipped knowledge with the active rule set
applied (element bands, ratio gates, components, on/off). Ids are never changed. Display flags:

* ``ruleEdited``   - the active rule set changes this family.
* ``ruleDisabled`` - the active rule set switches this family off.
* ``ratiosEdited`` / ``bandsEdited`` / ``componentsEdited`` - which part is changed.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List


def normalize_gate(gate: Dict[str, Any]) -> Dict[str, Any]:
    """CRI gates use name/numerator/denominator/rationale, CRIN gates num/den/note. Return both spellings."""
    num = gate.get("numerator", gate.get("num", ""))
    den = gate.get("denominator", gate.get("den", ""))
    return {
        **gate,
        "name": gate.get("name") or (f"{num} / {den} Ratio Gate" if num or den else "Ratio Gate"),
        "numerator": num,
        "denominator": den,
        "min": gate.get("min", 0.0),
        "max": gate.get("max", 0.0),
        "rationale": gate.get("rationale") or gate.get("note") or "Stoichiometric phase balance criterion",
    }


def _rules(workspace: str):
    """(family overrides, effective family settings, component id -> shown name); empty on a fresh install."""
    try:
        from services.rules import ruleset as R
        from services.rules.labels import display_labels
        rules = R.get_active_ruleset(workspace)
        eff = R.effective_settings(workspace, rules)
        return rules.overrides.get("families") or {}, eff.get("families") or {}, display_labels(workspace)[1]
    except Exception:  # no database yet (fresh install): the shipped rules apply
        return {}, {}, {}


def rules_version(workspace: str) -> int:
    try:
        from services.rules.ruleset import get_active_ruleset
        return int(get_active_ruleset(workspace).version or 0)
    except Exception:
        return 0


def gate_from_ratio(r: Dict[str, Any]) -> Dict[str, Any]:
    num, den = r.get("num", ""), r.get("den", "")
    return normalize_gate({"name": f"{num} / {den} Ratio Gate", "numerator": num, "denominator": den,
                           "min": r.get("min", 0.0), "max": r.get("max", 0.0), "rationale": r.get("note", "")})


def _band_row(el: str, band: Dict[str, Any], old: Dict[str, Any], discriminators) -> Dict[str, Any]:
    lo, hi = float(band.get("min", 0.0) or 0.0), float(band.get("max", 0.0) or 0.0)
    keep_mean = old and float(old.get("min_wt_pct", -1)) == lo and float(old.get("max_wt_pct", -1)) == hi
    mean = float(old.get("mean_wt_pct")) if keep_mean and old.get("mean_wt_pct") is not None else round((lo + hi) / 2.0, 2)
    role = "Required" if band.get("required") else ((old or {}).get("role") if (old or {}).get("role") not in (None, "Required") else "Allowed")
    return {**(old or {}), "element": el, "role": role, "required": bool(band.get("required")),
            "isDiscriminator": el in discriminators, "min_wt_pct": lo, "max_wt_pct": hi, "mean_wt_pct": mean,
            "rangeMin": lo, "rangeMax": hi, "barWidthPct": min(100, max(5, int(mean)))}


def annotate_families(families: Iterable[Dict[str, Any]], workspace: str, rules_url: str = "") -> List[Dict[str, Any]]:
    """Return the families with the rule-set view applied (bands, gates, components, flags)."""
    ov, eff, names = _rules(workspace)
    out: List[Dict[str, Any]] = []
    for fam in families:
        code = fam.get("code")
        spec = ov.get(code) or {}
        e = eff.get(code) or {}
        fam = dict(fam)
        discriminators = set(fam.get("discriminators") or [])
        # ratio gates the engine uses
        if "ratios" in e:
            fam["ratioGates"] = [gate_from_ratio(r) for r in e["ratios"]]
        else:
            fam["ratioGates"] = [normalize_gate(g) for g in (fam.get("ratioGates") or [])]
        # element bands the engine uses
        if "element_bands" in spec and e.get("element_bands"):
            old = {b.get("element"): b for b in (fam.get("elementBands") or [])}
            fam["elementBands"] = [_band_row(el, b, old.get(el) or {}, discriminators) for el, b in e["element_bands"].items()]
        # components in ranking order, supported first, with the shown names
        if "components" in spec or "low_prior_components" in spec:
            ids = list(e.get("components") or []) + list(e.get("low_prior_components") or [])
            if ids:
                fam["components"] = [names.get(c, c) for c in ids]
                fam["component_ids"] = ids
        fam["ratiosEdited"] = "ratios" in spec
        fam["bandsEdited"] = "element_bands" in spec
        fam["componentsEdited"] = "components" in spec or "low_prior_components" in spec
        fam.setdefault("foreign_elements", [])
        fam["ruleEdited"] = bool(spec)
        fam["ruleDisabled"] = spec.get("enabled") is False
        out.append(fam)
    return out
