"""
apps/rules/schema.py
====================
Rule-set settings schema v1 and its validator.

A rule set is a SPARSE override document applied in memory on top of the
shipped knowledge files; nothing here writes a file. ``validate_overrides``
returns one error object per invalid field::

    {"field": "families.CRIN-F4.element_bands.Cr", "code": "min_gt_max",
     "message": "min (2.2) must be <= max (0.6)"}

Types are checked before ranges, so ``"abc"`` gives ``invalid_type`` rather
than a crash. An empty list means the document is valid.
"""
from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
WORKSPACES = ("cri", "crin")
ENGINES = ("rule_engine", "historic_model", "combined")
SCHEMA_VERSION = 1

CRIN_ABSTENTION = {
    "identified_min_p": (0.0, 1.0, "probability"),
    "identified_min_margin": (0.0, 1.0, "probability"),
    "ambiguous_min_p": (0.0, 1.0, "probability"),
    "ood_l1_pct": (0.0, 100.0, "pct_open_low"),
}
CRI_ABSTENTION = {
    "min_compatibility": (0.0, 1.0, "probability"),
    "min_margin": (0.0, 1.0, "probability"),
    "min_evidence": (0.0, 1.0, "probability"),
    "component_min_compatibility": (0.0, 1.0, "probability"),
    "component_min_margin": (0.0, 1.0, "probability"),
}

MAX_RATIOS = 12
MAX_NOTE = 300


RULESET_SCHEMA: Dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DHATU BODH prediction rule set (sparse overrides)",
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "schema_version": {"const": SCHEMA_VERSION},
        "engine": {"enum": list(ENGINES)},
        "families": {
            "type": "object",
            "description": "keys: family ids of the workspace",
            "additionalProperties": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "enabled": {"type": "boolean"},
                    "label": {"type": "string", "minLength": 1, "maxLength": 80},
                    "ratios": {
                        "type": "array", "maxItems": MAX_RATIOS,
                        "description": "ratio gates of the family (replaces the shipped list)",
                        "items": {
                            "type": "object", "additionalProperties": False,
                            "required": ["num", "den", "min", "max"],
                            "properties": {"num": {"type": "string"}, "den": {"type": "string"},
                                           "min": {"type": "number", "minimum": 0, "maximum": 1000},
                                           "max": {"type": "number", "minimum": 0, "maximum": 1000},
                                           "note": {"type": "string", "maxLength": 300}},
                        },
                    },
                    "element_bands": {
                        "type": "object",
                        "additionalProperties": {
                            "type": "object", "additionalProperties": False,
                            "properties": {"min": {"type": "number", "minimum": 0, "maximum": 100},
                                           "max": {"type": "number", "minimum": 0, "maximum": 100},
                                           "required": {"type": "boolean"}},
                        },
                    },
                    "components": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                    "low_prior_components": {"type": "array", "items": {"type": "string"}, "uniqueItems": True},
                },
            },
        },
        "components": {
            "type": "object",
            "description": "keys: component ids of the workspace; only the shown name can change",
            "additionalProperties": {
                "type": "object", "additionalProperties": False,
                "properties": {"display_name": {"type": "string", "minLength": 1, "maxLength": 80}},
            },
        },
        "location_prior_weight": {"type": "number", "minimum": 0, "maximum": 2},
        "component_prior_weight": {"type": "number", "minimum": 0, "maximum": 1},
        "abstention": {
            "type": "object", "additionalProperties": False,
            "properties": {
                "crin": {"type": "object", "additionalProperties": False,
                         "properties": {k: {"type": "number"} for k in CRIN_ABSTENTION}},
                "cri": {"type": "object", "additionalProperties": False,
                        "properties": {k: {"type": "number"} for k in CRI_ABSTENTION}},
            },
        },
    },
}


# ---------------------------------------------------------------------------
# shipped vocabularies
# ---------------------------------------------------------------------------
def _read(rel: str) -> Dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def known_families(workspace: str) -> Dict[str, Dict]:
    if workspace == "cri":
        return _read("rule_engine/knowledge/materials.json").get("families", {})
    return _read("crin_engine/knowledge/material_families.json").get("families", {})


@lru_cache(maxsize=4)
def known_components(workspace: str) -> frozenset:
    if workspace == "cri":
        data = _read("rule_engine/knowledge/component_fingerprints.json")
        return frozenset((data.get("components") or data).keys())
    data = _read("crin_engine/knowledge/injector_components.json")
    return frozenset((data.get("components") or data).keys()) | {"NO_INJECTOR_SOURCE"}


@lru_cache(maxsize=1)
def known_elements() -> frozenset:
    from rule_engine.elements import ELEMENT_SYMBOLS

    return frozenset(ELEMENT_SYMBOLS)


# ---------------------------------------------------------------------------
# validator
# ---------------------------------------------------------------------------
def _err(field: str, code: str, message: str) -> Dict[str, str]:
    return {"field": field, "code": code, "message": message}


def _is_number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))


def _check_number(errors, field, v, lo, hi, kind="range") -> bool:
    if not _is_number(v):
        errors.append(_err(field, "invalid_type", f"{field} must be a number, got {type(v).__name__}"))
        return False
    code = "probability_out_of_range" if kind == "probability" else "out_of_range"
    if kind == "pct_open_low":
        if not (lo < v <= hi):
            errors.append(_err(field, "out_of_range", f"{field} must be in ({lo:g}, {hi:g}], got {v}"))
            return False
        return True
    if not (lo <= v <= hi):
        errors.append(_err(field, code, f"{field} must be in [{lo:g}, {hi:g}], got {v}"))
        return False
    return True


def _check_name(value: Any) -> str:
    from services.rules.labels import check_name
    return check_name(value)


def _check_ratios(errors, path: str, ratios: Any, elements) -> None:
    """Ratio gates of one family: element pairs with a [min, max] band and an optional note."""
    if not isinstance(ratios, list):
        errors.append(_err(path, "invalid_type", "ratios must be a list"))
        return
    if len(ratios) > MAX_RATIOS:
        errors.append(_err(path, "too_many", f"a family can have at most {MAX_RATIOS} ratio gates"))
    seen = set()
    for i, r in enumerate(ratios):
        p = f"{path}[{i}]"
        if not isinstance(r, dict):
            errors.append(_err(p, "invalid_type", "a ratio gate must be an object"))
            continue
        _check_unknown(errors, p, r, ("num", "den", "min", "max", "note"))
        ok_terms = True
        for k in ("num", "den"):
            if r.get(k) not in elements:
                errors.append(_err(f"{p}.{k}", "unknown_element", f"'{r.get(k)}' is not an element symbol"))
                ok_terms = False
        if ok_terms and r["num"] == r["den"]:
            errors.append(_err(p, "same_element", "numerator and denominator must be different elements"))
        elif ok_terms:
            key = (r["num"], r["den"])
            if key in seen:
                errors.append(_err(p, "duplicate_ratio", f"{r['num']}/{r['den']} is listed twice"))
            seen.add(key)
        lo_ok = _check_number(errors, f"{p}.min", r.get("min"), 0, 1000)
        hi_ok = _check_number(errors, f"{p}.max", r.get("max"), 0, 1000)
        if lo_ok and hi_ok and r["min"] > r["max"]:
            errors.append(_err(p, "min_gt_max", f"{r['num']}/{r['den']}: min {r['min']} is greater than max {r['max']}"))
        note = r.get("note", "")
        if "note" in r and (not isinstance(note, str) or len(note) > MAX_NOTE or any(c in note for c in "<>")):
            errors.append(_err(f"{p}.note", "invalid_name", f"the note must be text of at most {MAX_NOTE} characters without < or >"))


def _check_unknown(errors, prefix, obj: Dict, allowed) -> None:
    for k in obj:
        if k not in allowed:
            errors.append(_err(f"{prefix}.{k}" if prefix else str(k), "unknown_field", f"unknown setting '{k}'"))


def validate_overrides(workspace: str, payload: Any, check_effective: bool = True) -> List[Dict[str, str]]:
    """Validate a sparse override document for ``workspace`` ('cri' | 'crin')."""
    errors: List[Dict[str, str]] = []
    if workspace not in WORKSPACES:
        return [_err("workspace", "invalid_choice", f"workspace must be one of {WORKSPACES}")]
    if not isinstance(payload, dict):
        return [_err("", "invalid_type", "the rule set must be a JSON object")]
    _check_unknown(errors, "", payload, ("schema_version", "engine", "families", "components", "location_prior_weight",
                                         "component_prior_weight", "abstention"))

    if "schema_version" in payload and payload["schema_version"] != SCHEMA_VERSION:
        errors.append(_err("schema_version", "invalid_choice", f"schema_version must be {SCHEMA_VERSION}"))
    if "engine" in payload:
        if not isinstance(payload["engine"], str):
            errors.append(_err("engine", "invalid_type", "engine must be a string"))
        elif payload["engine"] not in ENGINES:
            errors.append(_err("engine", "invalid_choice", f"engine must be one of {', '.join(ENGINES)}"))

    fams_known = known_families(workspace)
    comps_known = known_components(workspace)
    elements = known_elements()
    disabled = set()
    fams = payload.get("families", {})
    if "families" in payload and not isinstance(fams, dict):
        errors.append(_err("families", "invalid_type", "families must be an object keyed by family id"))
        fams = {}
    for fid, spec in fams.items():
        base = f"families.{fid}"
        if fid not in fams_known:
            errors.append(_err(base, "unknown_family", f"'{fid}' is not a {workspace.upper()} family"))
            continue
        if not isinstance(spec, dict):
            errors.append(_err(base, "invalid_type", "family settings must be an object"))
            continue
        _check_unknown(errors, base, spec, ("enabled", "label", "ratios", "element_bands", "components", "low_prior_components"))
        if "ratios" in spec:
            _check_ratios(errors, f"{base}.ratios", spec["ratios"], elements)
        if "label" in spec:
            why = _check_name(spec["label"])
            if why:
                errors.append(_err(f"{base}.label", "invalid_name", why))
        if "enabled" in spec:
            if not isinstance(spec["enabled"], bool):
                errors.append(_err(f"{base}.enabled", "invalid_type", "enabled must be true or false"))
            elif spec["enabled"] is False:
                disabled.add(fid)
        bands = spec.get("element_bands", {})
        if "element_bands" in spec and not isinstance(bands, dict):
            errors.append(_err(f"{base}.element_bands", "invalid_type", "element_bands must be an object"))
            bands = {}
        for el, band in bands.items():
            bpath = f"{base}.element_bands.{el}"
            if el not in elements:
                errors.append(_err(bpath, "unknown_element", f"'{el}' is not an element symbol"))
                continue
            if not isinstance(band, dict):
                errors.append(_err(bpath, "invalid_type", "a band must be an object with min/max"))
                continue
            _check_unknown(errors, bpath, band, ("min", "max", "required"))
            ok_min = "min" not in band or _check_number(errors, f"{bpath}.min", band["min"], 0.0, 100.0)
            ok_max = "max" not in band or _check_number(errors, f"{bpath}.max", band["max"], 0.0, 100.0)
            if "required" in band and not isinstance(band["required"], bool):
                errors.append(_err(f"{bpath}.required", "invalid_type", "required must be true or false"))
            if ok_min and ok_max and "min" in band and "max" in band and band["min"] > band["max"]:
                errors.append(_err(bpath, "min_gt_max", f"min ({band['min']:g}) must be <= max ({band['max']:g})"))
        tiers = {}
        for key in ("components", "low_prior_components"):
            if key not in spec:
                continue
            lst = spec[key]
            path = f"{base}.{key}"
            if not isinstance(lst, list) or not all(isinstance(c, str) for c in lst):
                errors.append(_err(path, "invalid_type", f"{key} must be a list of component ids"))
                continue
            for i, c in enumerate(lst):
                if c not in comps_known:
                    errors.append(_err(f"{path}[{i}]", "unknown_component", f"'{c}' is not a {workspace.upper()} component id"))
            if len(set(lst)) != len(lst):
                errors.append(_err(path, "duplicate_component", f"{key} lists a component twice"))
            tiers[key] = set(lst)
        if len(tiers) == 2 and tiers["components"] & tiers["low_prior_components"]:
            both = sorted(tiers["components"] & tiers["low_prior_components"])
            errors.append(_err(f"{base}.low_prior_components", "duplicate_component",
                               f"{', '.join(both)} cannot be in both tiers"))

    if "location_prior_weight" in payload:
        _check_number(errors, "location_prior_weight", payload["location_prior_weight"], 0.0, 2.0)
    if "component_prior_weight" in payload:
        _check_number(errors, "component_prior_weight", payload["component_prior_weight"], 0.0, 1.0, "probability")

    abst = payload.get("abstention", {})
    if "abstention" in payload and not isinstance(abst, dict):
        errors.append(_err("abstention", "invalid_type", "abstention must be an object"))
        abst = {}
    _check_unknown(errors, "abstention", abst, ("crin", "cri"))
    for ws, spec_map in (("crin", CRIN_ABSTENTION), ("cri", CRI_ABSTENTION)):
        block = abst.get(ws, {})
        if ws in abst and not isinstance(block, dict):
            errors.append(_err(f"abstention.{ws}", "invalid_type", "must be an object"))
            continue
        _check_unknown(errors, f"abstention.{ws}", block, spec_map)
        ok = {}
        for k, (lo, hi, kind) in spec_map.items():
            if k in block:
                ok[k] = _check_number(errors, f"abstention.{ws}.{k}", block[k], lo, hi, kind)
        if ws == "crin" and ok.get("identified_min_p") and ok.get("ambiguous_min_p"):
            if block["ambiguous_min_p"] > block["identified_min_p"]:
                errors.append(_err("abstention.crin.ambiguous_min_p", "threshold_order",
                                   "ambiguous_min_p must be <= identified_min_p"))

    comp_names = payload.get("components", {})
    if "components" in payload and not isinstance(comp_names, dict):
        errors.append(_err("components", "invalid_type", "components must be an object keyed by component id"))
        comp_names = {}
    for cid, spec in comp_names.items():
        base = f"components.{cid}"
        if cid not in comps_known:
            errors.append(_err(base, "unknown_component", f"'{cid}' is not a {workspace.upper()} component id"))
            continue
        if not isinstance(spec, dict):
            errors.append(_err(base, "invalid_type", "component settings must be an object"))
            continue
        _check_unknown(errors, base, spec, ("display_name",))
        if "display_name" in spec:
            why = _check_name(spec["display_name"])
            if why:
                errors.append(_err(f"{base}.display_name", "invalid_name", why))
    if not errors:
        from services.rules.labels import duplicate_names
        fam_new = {fid: s["label"].strip() for fid, s in fams.items() if isinstance(s, dict) and isinstance(s.get("label"), str)}
        comp_new = {cid: s["display_name"].strip() for cid, s in comp_names.items()
                    if isinstance(s, dict) and isinstance(s.get("display_name"), str)}
        for field, name in duplicate_names(workspace, fam_new, comp_new):
            errors.append(_err(field, "duplicate_name", f"the name '{name}' is already used by another entry"))
    if len([f for f in fams_known if f not in disabled]) == 0:
        errors.append(_err("families", "empty_rule_set", "at least one family must stay enabled"))

    if check_effective and not errors and workspace == "cri":
        from services.rules.ruleset import build_cri_kb_data
        from rule_engine.validator import validate_knowledge_base

        report = validate_knowledge_base(build_cri_kb_data(payload))
        if not report.get("is_valid", True):
            for issue in report.get("issues", [])[:20]:
                errors.append(_err("families", "knowledge_invalid", str(issue)))
    return errors
