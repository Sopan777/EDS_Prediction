"""
tests/tools/baseline_common.py
==============================
Fixed inputs and helpers shared by tests/tools/capture_baseline.py (which
writes tests/data/baseline_snapshots/ on the UNFIXED code) and
tests/test_preservation.py (which compares the current code to it).
"""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
SNAP = ROOT / "tests" / "data" / "baseline_snapshots"

#: Ten fixed inputs used for the API contract and default-prediction snapshots.
FIXED_INPUTS: Dict[str, Dict[str, Any]] = {
    "plain_carbon": {"spectra": [{"Fe": 98.6, "Mn": 0.6, "Si": 0.3, "C": 0.5}]},
    "mn15_steel": {"spectra": [{"Fe": 97.6, "Mn": 1.5, "Si": 0.3, "C": 0.6}]},
    "bearing_100cr6": {"spectra": [{"Fe": 96.9, "Cr": 1.45, "Mn": 0.35, "Si": 0.25, "C": 1.0}]},
    "stainless_304": {"spectra": [{"Fe": 71.3, "Cr": 18.2, "Ni": 8.4, "Mn": 1.6, "Si": 0.5}]},
    "bronze_cusn": {"spectra": [{"Cu": 88.5, "Sn": 10.5, "P": 0.4, "Fe": 0.3}]},
    "hss": {"spectra": [{"Fe": 78.0, "W": 6.0, "Mo": 5.0, "Cr": 4.0, "V": 2.0, "C": 5.0}]},
    "zinc_coated": {"spectra": [{"Zn": 60.0, "Fe": 30.0, "O": 10.0}]},
    "polymer": {"spectra": [{"C": 60.0, "O": 30.0, "F": 10.0}]},
    "cr_mn_case": {"spectra": [{"Fe": 96.6, "Cr": 1.1, "Mn": 1.25, "Si": 0.3, "C": 0.75}], "location": "Z Hole"},
    "multi_spectrum": {"spectra": [{"Fe": 98.4, "Mn": 0.7, "Si": 0.3, "C": 0.6},
                                   {"Fe": 98.1, "Mn": 0.8, "Si": 0.4, "C": 0.7}], "location": "IC Stud"},
}

CRIN_ARTIFACTS = [
    "data/historic/crin_sites.csv",
    "data/historic/crin_spectra.jsonl",
    "crin_engine/knowledge/crin_historic_model.json",
    "data/historic/crin_validation.json",
]
KNOWLEDGE_FILES = sorted(
    [str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "rule_engine" / "knowledge").glob("*.json")]
    + [str(p.relative_to(ROOT)).replace("\\", "/") for p in (ROOT / "crin_engine" / "knowledge").glob("*.json")]
    + ["rule_engine/rules/rules.json"]
)
UNMANAGED_TABLES = ["analysis_history", "audit_logs", "ratio_gates", "users", "alloy_presets",
                    "reports", "prediction_feedback"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def seeded_compositions(n: int = 120, seed: int = 1234) -> List[Dict[str, float]]:
    """Deterministic random compositions around common injector materials."""
    rng = random.Random(seed)
    bases = [
        {"Fe": 98.0, "Mn": 0.7, "Si": 0.3, "C": 1.0},
        {"Fe": 97.0, "Mn": 1.4, "Si": 0.3, "C": 1.3},
        {"Fe": 96.0, "Cr": 1.4, "Mn": 0.4, "Si": 0.3, "C": 1.9},
        {"Fe": 95.5, "Cr": 1.1, "Mn": 1.2, "Si": 0.3, "C": 1.9},
        {"Fe": 70.0, "Cr": 18.0, "Ni": 8.5, "Mn": 1.5, "Si": 0.5, "C": 1.5},
        {"Fe": 76.0, "W": 6.0, "Mo": 5.0, "Cr": 4.0, "V": 2.0, "C": 7.0},
        {"Cu": 85.0, "Sn": 9.0, "C": 4.0, "O": 2.0},
        {"Zn": 55.0, "Fe": 30.0, "O": 10.0, "C": 5.0},
        {"Fe": 95.0, "Si": 1.6, "Cr": 0.7, "Mn": 0.6, "C": 2.1},
        {"C": 55.0, "O": 25.0, "F": 15.0, "Si": 5.0},
    ]
    out = []
    for i in range(n):
        b = bases[i % len(bases)]
        comp = {}
        for el, v in b.items():
            comp[el] = round(max(0.0, v * (1 + rng.gauss(0, 0.08))), 2)
        out.append(comp)
    return out


def type_name(v: Any) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, list):
        return "array"
    if isinstance(v, dict):
        return "object"
    return type(v).__name__


def type_map(obj: Any, prefix: str = "$", out: Dict[str, set] = None) -> Dict[str, set]:
    """Recursive path -> set of JSON types. List elements share the path ``p[]``."""
    if out is None:
        out = {}
    out.setdefault(prefix, set()).add(type_name(obj))
    if isinstance(obj, dict):
        for k, v in obj.items():
            type_map(v, f"{prefix}.{k}", out)
    elif isinstance(obj, list):
        for v in obj:
            type_map(v, f"{prefix}[]", out)
    return out


def jsonable_type_map(obj: Any) -> Dict[str, List[str]]:
    return {k: sorted(v) for k, v in sorted(type_map(obj).items())}


def crin_particle_summary(res: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "class": res.get("class"),
        "family_code": res.get("family_code"),
        "decision": res.get("decision"),
        "confidence": res.get("confidence"),
        "components": [c.get("component_id") for c in res.get("components", [])],
    }


def cri_prediction_summary(res: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "decision": res.get("decision"),
        "familyCode": res.get("familyCode"),
        "compatibility": round(float(res.get("compatibility") or 0.0), 6),
        "caveats": list(res.get("caveats") or []),
        "candidates": [c.get("component_id") for c in res.get("candidateComponents", [])],
        "perSpectrum": [
            {"decision": s.get("decision"), "familyCode": s.get("familyCode"),
             "compatibility": round(float(s.get("compatibility") or 0.0), 6),
             "candidates": [c.get("component_id") for c in s.get("candidateComponents", [])]}
            for s in res.get("perSpectrum", [])
        ],
    }


def load_json(name: str):
    return json.loads((SNAP / name).read_text(encoding="utf-8"))
