"""
crin_engine/reference_loader.py
===============================
Loads and caches CRIN component fingerprints and NaP production stations.
"""

import json
from pathlib import Path
from typing import Dict, Any, Optional

KNOWLEDGE_DIR = Path(__file__).resolve().parent / "knowledge"

_INJECTOR_CACHE: Optional[Dict[str, Any]] = None
_ALIASES_CACHE: Optional[Dict[str, Any]] = None
_NAP_CACHE: Optional[Dict[str, Any]] = None
_FAMILIES_CACHE: Optional[Dict[str, Any]] = None

def load_crin_material_families(force_reload: bool = False) -> Dict[str, Any]:
    global _FAMILIES_CACHE
    if _FAMILIES_CACHE is not None and not force_reload:
        return _FAMILIES_CACHE
    
    path = KNOWLEDGE_DIR / "material_families.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    from rule_engine.validator import validate_component_tiers
    problems = [fid + ": " + m for fid, fam in data.get("families", {}).items() for m in validate_component_tiers(fam)]
    if problems:
        raise ValueError("invalid CRIN material_families.json: " + "; ".join(problems))
    _FAMILIES_CACHE = data
    return _FAMILIES_CACHE


def load_crin_components(force_reload: bool = False) -> Dict[str, Any]:
    global _INJECTOR_CACHE
    if _INJECTOR_CACHE is not None and not force_reload:
        return _INJECTOR_CACHE
    
    path = KNOWLEDGE_DIR / "injector_components.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        _INJECTOR_CACHE = json.load(f)
    return _INJECTOR_CACHE

def load_crin_aliases(force_reload: bool = False) -> Dict[str, Any]:
    global _ALIASES_CACHE
    if _ALIASES_CACHE is not None and not force_reload:
        return _ALIASES_CACHE
    
    path = KNOWLEDGE_DIR / "component_aliases.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        _ALIASES_CACHE = json.load(f)
    return _ALIASES_CACHE

def load_crin_nap_stations(force_reload: bool = False) -> Dict[str, Any]:
    global _NAP_CACHE
    if _NAP_CACHE is not None and not force_reload:
        return _NAP_CACHE
    
    path = KNOWLEDGE_DIR / "nap_stations.json"
    if not path.exists():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        _NAP_CACHE = json.load(f)
    return _NAP_CACHE

def save_crin_component_customization(cid: str, updates: dict) -> bool:
    """Save user modifications to a CRIN component."""
    kb = load_crin_components(force_reload=True)
    if "components" not in kb or cid not in kb["components"]:
        return False
    
    comp = kb["components"][cid]
    if "display_name" in updates:
        comp["display_name"] = updates["display_name"].strip()
    if "material_grade" in updates:
        comp["material_grade"] = updates["material_grade"].strip()
    if "discriminator_elements" in updates and isinstance(updates["discriminator_elements"], list):
        comp["discriminator_elements"] = updates["discriminator_elements"]
    if "critical_notes" in updates:
        comp["critical_notes"] = updates["critical_notes"].strip()

    path = KNOWLEDGE_DIR / "injector_components.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(kb, f, indent=2)
    load_crin_components(force_reload=True)
    return True
