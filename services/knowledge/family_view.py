"""
services/knowledge/family_view.py
=================================
One shape for a material family on the CRI and the CRIN Knowledge Base page, so both sites
render the same markup (templates/partials/kb_families.html).

The shipped names and ids are never changed here. The helpers only add display flags:

* ``ruleEdited``   - the active rule set changes this family (bands, components or on/off).
* ``ruleDisabled`` - the active rule set switches this family off.
* ``rulesUrl``     - the prediction-rules page of the workspace, opened on this family.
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


def _family_overrides(workspace: str) -> Dict[str, Any]:
    try:
        from services.rules.ruleset import get_active_ruleset
        return get_active_ruleset(workspace).overrides.get("families") or {}
    except Exception:  # no database yet (fresh install): the shipped rules apply
        return {}


def rules_version(workspace: str) -> int:
    try:
        from services.rules.ruleset import get_active_ruleset
        return int(get_active_ruleset(workspace).version or 0)
    except Exception:
        return 0


def _effective_ratios(workspace: str) -> Dict[str, List[Dict[str, Any]]]:
    """family id -> the ratio gates the engine really uses (shipped list with the active rule set applied)."""
    try:
        from services.rules import ruleset as R
        eff = R.effective_settings(workspace, R.get_active_ruleset(workspace))
        return {fid: f.get("ratios", []) for fid, f in eff["families"].items()}
    except Exception:
        return {}


def gate_from_ratio(r: Dict[str, Any]) -> Dict[str, Any]:
    num, den = r.get("num", ""), r.get("den", "")
    return normalize_gate({"name": f"{num} / {den} Ratio Gate", "numerator": num, "denominator": den,
                           "min": r.get("min", 0.0), "max": r.get("max", 0.0), "rationale": r.get("note", "")})


def annotate_families(families: Iterable[Dict[str, Any]], workspace: str, rules_url: str) -> List[Dict[str, Any]]:
    """Return the families with the common fields filled in (existing values are kept)."""
    ov = _family_overrides(workspace)
    ratios = _effective_ratios(workspace)
    out: List[Dict[str, Any]] = []
    for fam in families:
        spec = ov.get(fam.get("code")) or {}
        fam = dict(fam)
        # The gates shown are the ones the engine uses (shipped list with the active rule set applied).
        if fam.get("code") in ratios:
            fam["ratioGates"] = [gate_from_ratio(r) for r in ratios[fam["code"]]]
        else:
            fam["ratioGates"] = [normalize_gate(g) for g in (fam.get("ratioGates") or [])]
        fam["ratiosEdited"] = "ratios" in spec
        fam.setdefault("foreign_elements", [])
        fam["ruleEdited"] = bool(spec)
        fam["ruleDisabled"] = spec.get("enabled") is False
        fam["rulesUrl"] = f"{rules_url}?family={fam.get('code')}"
        out.append(fam)
    return out
