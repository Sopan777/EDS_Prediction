"""
services/rules/labels.py
========================
Display names of material families and components, changeable per workspace through the rule set.

* A rename is stored in the rule set (``families.<id>.label`` and ``components.<id>.display_name``),
  so it is versioned and "Reset to defaults" brings the shipped names back.
* Ids, aliases, knowledge files and the engine inputs are never touched. Matching, scoring and the
  rules keep working with the original names. A rename only replaces the *shown* text:
  prediction results, the Knowledge Base pages and the report editor.
* Results saved before the rename keep the name they were saved with.

``apply_labels(workspace, data)`` walks a result and replaces every string that equals a shipped
name of a renamed family or component. ``display_labels(workspace)`` is the id -> name view used by pages.
"""
from __future__ import annotations

import functools
import json
import re
from typing import Any, Dict, List, Tuple

MAX_NAME = 80
_CONTROL = re.compile(r"[\x00-\x1f\x7f<>]")


# ---------------------------------------------------------------------------
# shipped names (the strings the engines print today)
# ---------------------------------------------------------------------------
def _read(rel: str) -> Dict[str, Any]:
    from services.rules.ruleset import ROOT
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


@functools.lru_cache(maxsize=2)
def shipped_names(workspace: str) -> Tuple[Dict[str, List[str]], Dict[str, List[str]]]:
    """(family id -> shipped names, component id -> shipped names). Every spelling the engines print."""
    fams: Dict[str, List[str]] = {}
    comps: Dict[str, List[str]] = {}

    def add(target, key, name):
        name = str(name or "").strip()
        if name and name != key and name not in target.setdefault(key, []):
            target[key].append(name)

    if workspace == "cri":
        for fid, f in _read("rule_engine/knowledge/materials.json").get("families", {}).items():
            add(fams, fid, f.get("label"))
        fp = _read("rule_engine/knowledge/component_fingerprints.json")
        for cid, c in (fp.get("components") or fp).items():
            add(comps, cid, c.get("display_name"))
        try:
            from rule_engine.historic_particle import component_names
            for cid, name in component_names().items():
                add(comps, cid, name)
        except Exception:
            pass
    else:
        for fid, f in _read("crin_engine/knowledge/material_families.json").get("families", {}).items():
            add(fams, fid, f.get("label"))
        try:
            from crin_engine.particle import CLASS_INFO
            for info in CLASS_INFO.values():
                add(fams, info.get("family_code"), info.get("label"))
        except Exception:
            pass
        inj = _read("crin_engine/knowledge/injector_components.json")
        for cid, c in (inj.get("components") or inj).items():
            add(comps, cid, c.get("display_name"))
    return fams, comps


def default_names(workspace: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """(family id -> primary shipped name, component id -> primary shipped name) for the rules page."""
    if workspace == "cri":
        fams = {fid: f.get("label", fid) for fid, f in _read("rule_engine/knowledge/materials.json").get("families", {}).items()}
        fp = _read("rule_engine/knowledge/component_fingerprints.json")
        comps = {cid: c.get("display_name", cid) for cid, c in (fp.get("components") or fp).items()}
    else:
        fams = {fid: f.get("label", fid) for fid, f in _read("crin_engine/knowledge/material_families.json").get("families", {}).items()}
        inj = _read("crin_engine/knowledge/injector_components.json")
        comps = {cid: c.get("display_name", cid) for cid, c in (inj.get("components") or inj).items()}
    return fams, comps


# ---------------------------------------------------------------------------
# validation (called by apps.rules.schema.validate_overrides)
# ---------------------------------------------------------------------------
def check_name(value: Any) -> str:
    """'' when the name is acceptable, else the reason."""
    if not isinstance(value, str):
        return "a name must be text"
    v = value.strip()
    if not v:
        return "a name cannot be empty"
    if len(v) > MAX_NAME:
        return f"a name can have at most {MAX_NAME} characters"
    if _CONTROL.search(v):
        return "a name cannot contain control characters or < >"
    return ""


def duplicate_names(workspace: str, fam_new: Dict[str, str], comp_new: Dict[str, str]) -> List[Tuple[str, str]]:
    """Names that would be shown for two different families (or two components). [(kind id, name)]"""
    out: List[Tuple[str, str]] = []
    for kind, new, base in (("families", fam_new, default_names(workspace)[0]),
                            ("components", comp_new, default_names(workspace)[1])):
        eff = {**base, **new}
        seen: Dict[str, str] = {}
        for ident, name in eff.items():
            key = str(name).strip().lower()
            if key in seen and (ident in new or seen[key] in new):
                out.append((f"{kind}.{ident if ident in new else seen[key]}", str(name)))
            seen.setdefault(key, ident)
    return out


# ---------------------------------------------------------------------------
# active labels
# ---------------------------------------------------------------------------
def _overrides(workspace: str) -> Dict[str, Any]:
    try:
        from services.rules.ruleset import get_active_ruleset
        return get_active_ruleset(workspace).overrides
    except Exception:  # no database yet: the shipped names apply
        return {}


def label_overrides(workspace: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    o = _overrides(workspace)
    fams = {fid: s["label"] for fid, s in (o.get("families") or {}).items() if isinstance(s, dict) and s.get("label")}
    comps = {cid: s["display_name"] for cid, s in (o.get("components") or {}).items()
             if isinstance(s, dict) and s.get("display_name")}
    return fams, comps


def display_labels(workspace: str) -> Tuple[Dict[str, str], Dict[str, str]]:
    """(family id -> shown name, component id -> shown name) with the active renames applied."""
    fam_default, comp_default = default_names(workspace)
    fam_new, comp_new = label_overrides(workspace)
    return {**fam_default, **fam_new}, {**comp_default, **comp_new}


@functools.lru_cache(maxsize=32)
def _rename_map(workspace: str, fam_json: str, comp_json: str) -> Dict[str, str]:
    fam_new, comp_new = json.loads(fam_json), json.loads(comp_json)
    shipped_f, shipped_c = shipped_names(workspace)
    default_f, default_c = default_names(workspace)
    out: Dict[str, str] = {}
    for new, shipped, default in ((fam_new, shipped_f, default_f), (comp_new, shipped_c, default_c)):
        for ident, name in new.items():
            for old in set(shipped.get(ident, [])) | {default.get(ident, "")}:
                if old and old != name:
                    out[old] = name
    return out


def rename_map(workspace: str) -> Dict[str, str]:
    fam_new, comp_new = label_overrides(workspace)
    if not fam_new and not comp_new:
        return {}
    return _rename_map(workspace, json.dumps(fam_new, sort_keys=True), json.dumps(comp_new, sort_keys=True))


@functools.lru_cache(maxsize=32)
def _pattern(workspace: str, fam_json: str, comp_json: str):
    """One regex over every shipped name (longest first), so a name that contains another name is kept whole."""
    import re as _re
    rename = _rename_map(workspace, fam_json, comp_json)
    shipped_f, shipped_c = shipped_names(workspace)
    default_f, default_c = default_names(workspace)
    every = {n for names in list(shipped_f.values()) + list(shipped_c.values()) for n in names}
    every |= set(default_f.values()) | set(default_c.values()) | set(rename)
    names = sorted((n for n in every if len(n) >= 3), key=len, reverse=True)
    rx = _re.compile(r"(?<![\w])(?:" + "|".join(_re.escape(n) for n in names) + r")(?![\w])")
    return rx, rename


def _sub_text(text: str, rx, rename: Dict[str, str]) -> str:
    return rx.sub(lambda m: rename.get(m.group(0), m.group(0)), text)


def _walk(obj: Any, rx, rename: Dict[str, str]) -> Any:
    if isinstance(obj, str):
        return _sub_text(obj, rx, rename) if obj else obj
    if isinstance(obj, list):
        return [_walk(x, rx, rename) for x in obj]
    if isinstance(obj, tuple):
        return tuple(_walk(x, rx, rename) for x in obj)
    if isinstance(obj, dict):
        return {k: _walk(v, rx, rename) for k, v in obj.items()}
    return obj


def apply_labels(workspace: str, data: Any) -> Any:
    """Replace shipped names by the renamed ones in a result. Returns ``data`` itself when nothing is renamed.

    Whole names are replaced inside sentences too ("Identified as <name>"). A longer name that contains a
    renamed one (for example "Plain Carbon Steel (Leaded / Free-Cutting)") is left as it is.
    """
    fam_new, comp_new = label_overrides(workspace)
    if not fam_new and not comp_new:
        return data
    rx, rename = _pattern(workspace, json.dumps(fam_new, sort_keys=True), json.dumps(comp_new, sort_keys=True))
    return _walk(data, rx, rename) if rename else data

def with_display_labels(workspace: str):
    """Decorator for the prediction entry points: rename the names in the returned result."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            return apply_labels(workspace, fn(*args, **kwargs))
        return wrapper
    return deco
