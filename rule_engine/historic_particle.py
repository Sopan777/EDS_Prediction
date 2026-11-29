"""
rule_engine/historic_particle.py
================================
CRI particle model learned from the analysts' historic CRI reports
(design.md B.1). It is the CRIN particle model (crin_engine/particle.py)
applied to the CRI vocabulary:

* classes are CRI family ids (``F1a`` ... ``F8b``) plus ``EXTERNAL``;
* each historic particle becomes one prototype (element-wise median of its
  metallic spectra, metal basis); classes with fewer than
  ``MIN_PARTICLES_DATA`` particles also get a prototype from the rule bands in
  ``rule_engine/knowledge/materials.json``;
* component priors are rank-weighted (``1 / (1 + 0.6 * rank)``) per class and
  per (class, location), blended with ``w = lt / (lt + 5)``;
* abstention (unknown / ambiguous / insufficient_data) and the 0.95 caps are
  kept.

The kernel, spectrum typing and robust distance are imported from
crin_engine/particle.py (that file is not modified). The model file is
rule_engine/knowledge/cri_historic_model.json, written by
training/build_cri_historic_model.py.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from crin_engine.particle import (
    BANDWIDTH_INFLATE, FEATURES, SCALE_FLOOR, _class_score, _quantile, spectrum_features,
)
from rule_engine.historic_labels import normalize_cri_location

KNOWLEDGE = Path(__file__).resolve().parent / "knowledge"
MODEL_PATH = KNOWLEDGE / "cri_historic_model.json"
MATERIALS_PATH = KNOWLEDGE / "materials.json"
FINGERPRINTS_PATH = KNOWLEDGE / "component_fingerprints.json"

MIN_PARTICLES_DATA = 15
LOCATION_PRIOR_WEIGHT = 0.5
LOCATION_ALPHA = 15.0
OOD_L1_PCT = 12.0
MAX_CONFIDENCE = 0.95
EXTERNAL = "EXTERNAL"
IDENTIFIED_MIN_P = 0.70
IDENTIFIED_MIN_MARGIN = 0.35
AMBIGUOUS_MIN_P = 0.45


def _cap(v: float) -> float:
    return round(min(MAX_CONFIDENCE, max(0.0, v)), 3)


@lru_cache(maxsize=1)
def _materials() -> Dict:
    return json.loads(MATERIALS_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _fingerprints() -> Dict[str, Dict]:
    data = json.loads(FINGERPRINTS_PATH.read_text(encoding="utf-8"))
    return data.get("components", data)


@lru_cache(maxsize=1)
def component_names() -> Dict[str, str]:
    return {cid: fp.get("display_name", cid) for cid, fp in _fingerprints().items()}


@lru_cache(maxsize=1)
def family_components() -> Dict[str, List[str]]:
    """Family id -> fingerprint component ids (materials.json lists display names)."""
    by_name = {fp.get("display_name", cid).strip().lower(): cid for cid, fp in _fingerprints().items()}
    out: Dict[str, List[str]] = {}
    for fid, fam in _materials().get("families", {}).items():
        ids = []
        for name in fam.get("components", []):
            cid = by_name.get(str(name).strip().lower())
            if cid and cid not in ids:
                ids.append(cid)
        out[fid] = ids
    return out


def _rule_prototype(fid: str, bandwidth: Dict[str, float]) -> Optional[Dict]:
    fam = _materials().get("families", {}).get(fid)
    if not fam:
        return None
    x, h = {}, {}
    for el in FEATURES:
        spec = fam.get("elements", {}).get(el)
        if spec:
            lo, hi = spec.get("band_wt", [0.0, 0.0])
            lo, hi = max(0.0, float(lo)), min(100.0, float(hi))
            mean = float(spec.get("mean_wt", (lo + hi) / 2.0))
            x[el] = max(0.0, min(100.0, mean))
            h[el] = max(bandwidth[el], (hi - lo) / 4.0)
        else:
            x[el] = 0.0
            h[el] = bandwidth[el]
    return {"x": x, "h": h, "rule": True}


# ---------------------------------------------------------------------------
# fit
# ---------------------------------------------------------------------------
def fit_model(spectra_rows: Iterable[Dict], site_rows: Iterable[Dict]) -> Dict:
    """spectra_rows: dicts with site_key, values, family_code;
    site_rows: dicts with site_key, family_code, components ('A|B'), location."""
    site_rows = list(site_rows)
    keep = {r["site_key"] for r in site_rows}
    per_particle: Dict[str, List[Dict]] = defaultdict(list)
    particle_class: Dict[str, str] = {}
    n_spec: Counter = Counter()
    for r in spectra_rows:
        cls = r.get("family_code") or ""
        if not cls or cls == EXTERNAL or r["site_key"] not in keep:
            continue
        f = spectrum_features(r["values"])
        if f["type"] != "metallic":
            continue
        per_particle[r["site_key"]].append(f["x"])
        particle_class[r["site_key"]] = cls
        n_spec[cls] += 1

    within: Dict[str, List[float]] = defaultdict(list)
    prototypes: Dict[str, List[Dict]] = defaultdict(list)
    for key, xs in per_particle.items():
        proto = {el: round(_quantile([x.get(el, 0.0) for x in xs], 0.5), 4) for el in FEATURES}
        prototypes[particle_class[key]].append({"x": proto})
        if len(xs) >= 2:
            for el in FEATURES:
                vals = [x.get(el, 0.0) for x in xs]
                med = _quantile(vals, 0.5)
                within[el].append(_quantile([abs(v - med) for v in vals], 0.5) * 1.4826)
    bandwidth = {el: round(BANDWIDTH_INFLATE * max(SCALE_FLOOR[el], _quantile(within.get(el, [0.0]), 0.75)), 4)
                 for el in FEATURES}

    classes: Dict[str, Dict] = {}
    for fid in _materials().get("families", {}):
        protos = list(prototypes.get(fid, []))
        n_part = len(protos)
        source = "historic"
        if n_part < MIN_PARTICLES_DATA:
            rule = _rule_prototype(fid, bandwidth)
            if rule:
                protos.append(rule)
                source = "historic+rules" if n_part else "rules"
        if protos:
            classes[fid] = {"prototypes": protos, "n_particles": n_part, "n_spectra": n_spec.get(fid, 0), "source": source}

    cls_count = Counter(r["family_code"] for r in site_rows if r.get("family_code") in classes)
    loc_count: Dict[str, Counter] = defaultdict(Counter)
    comp_cls: Dict[str, Counter] = defaultdict(Counter)
    comp_cls_loc: Dict[str, Counter] = defaultdict(Counter)
    for r in site_rows:
        cls = r.get("family_code") or ""
        loc = r.get("location") or "OTHER"
        if cls in classes:
            loc_count[loc][cls] += 1
        comps = [c for c in (r.get("components") or "").split("|") if c]
        if not comps or cls not in classes:
            continue
        for rank, c in enumerate(comps):
            w = 1.0 / (1.0 + 0.6 * rank)
            comp_cls[cls][c] += w
            comp_cls_loc[f"{cls}|{loc}"][c] += w
    return {
        "version": 1,
        "workspace": "cri",
        "features": FEATURES,
        "bandwidth": bandwidth,
        "classes": classes,
        "class_counts": dict(cls_count),
        "location_class_counts": {k: dict(v) for k, v in loc_count.items()},
        "component_priors": {k: dict(v) for k, v in comp_cls.items()},
        "component_priors_by_location": {k: dict(v) for k, v in comp_cls_loc.items()},
        "n_particles": len(site_rows),
    }


# ---------------------------------------------------------------------------
# inference
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def load_model() -> Dict:
    if not MODEL_PATH.exists():
        return {}
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


def _location_prior(model: Dict, cls: str, location: str, weight: float) -> float:
    counts = model.get("class_counts", {})
    total = sum(counts.values()) or 1
    k = max(1, len(model.get("classes", {})))
    p_global = (counts.get(cls, 0) + 1.0) / (total + k)
    loc_counts = model.get("location_class_counts", {}).get(location, {})
    n_loc = sum(loc_counts.values())
    p = (loc_counts.get(cls, 0) + LOCATION_ALPHA * p_global) / (n_loc + LOCATION_ALPHA)
    return weight * max(math.log(p), math.log(p_global) - 1.5)


def component_shares(model: Dict, cls: str, location: str) -> Dict[str, Dict[str, float]]:
    """Historic share of each component for a class at a location (blended priors)."""
    pri = model.get("component_priors", {}).get(cls, {})
    loc_pri = model.get("component_priors_by_location", {}).get(f"{cls}|{location}", {})
    total = sum(pri.values())
    scores = {c: v / total for c, v in pri.items()} if total else {}
    if loc_pri:
        lt = sum(loc_pri.values())
        w = lt / (lt + 5.0)
        for c in set(scores) | set(loc_pri):
            scores[c] = (1 - w) * scores.get(c, 0.0) + w * loc_pri.get(c, 0.0) / lt
    return {c: {"share": s, "support": round(pri.get(c, 0.0), 3)} for c, s in scores.items()}


def rank_components(model: Dict, cls: str, location: str, top_k: int = 6) -> List[Dict]:
    names = component_names()
    shares = component_shares(model, cls, location)
    ranked = sorted(shares.items(), key=lambda kv: -kv[1]["share"])[:top_k]
    out = [{
        "component_id": c, "display_name": names.get(c, c.replace("_", " ").title()),
        "share": _cap(v["share"]), "historic_support": v["support"], "basis": "historic analyst reports",
    } for c, v in ranked]
    if len(out) < top_k:
        seen = {c["component_id"] for c in out}
        for c in family_components().get(cls, []):
            if c not in seen and len(out) < top_k:
                out.append({"component_id": c, "display_name": names.get(c, c), "share": 0.0,
                            "historic_support": 0.0, "basis": "material family membership (no historic cases)"})
    return out


def predict_cri_particle(
    spectra: List[Dict[str, float]],
    location_hint: Optional[str] = None,
    model: Optional[Dict] = None,
    location_prior_weight: float = LOCATION_PRIOR_WEIGHT,
    enabled_classes: Optional[Iterable[str]] = None,
) -> Dict:
    model = model if model is not None else load_model()
    location = normalize_cri_location(location_hint) if location_hint else "OTHER"
    feats = [spectrum_features(s) for s in spectra if s]
    n = len(feats)
    types = Counter(f["type"] for f in feats)
    base = {"location": location, "n_spectra": n, "spectrum_types": dict(types),
            "model_available": bool(model.get("classes")), "model": "cri_historic_particle_model"}
    if n == 0 or types.get("insufficient", 0) == n:
        return {**base, "decision": "insufficient_data", "family_code": "ABSTAIN", "confidence": 0.0,
                "probability": 0.0, "components": [], "alternatives": [], "is_external": False,
                "reason": "No spectrum carries enough elemental signal for a material decision."}
    metallic = [f["x"] for f in feats if f["type"] == "metallic"]
    nonmetal = (types.get("organic", 0) + types.get("oxide", 0)) / n
    if not metallic or nonmetal >= 0.6:
        return {**base, "decision": "identified", "family_code": EXTERNAL, "is_external": True,
                "confidence": _cap(0.55 + 0.35 * nonmetal), "probability": _cap(nonmetal), "components": [],
                "alternatives": [], "reason": "Spectra are dominated by C/O (organic) or oxide formers: not an injector metal."}
    classes = model.get("classes", {})
    if enabled_classes is not None:
        allowed = set(enabled_classes)
        classes = {k: v for k, v in classes.items() if k in allowed}
    if not classes:
        return {**base, "decision": "unknown", "family_code": "ABSTAIN", "confidence": 0.0, "probability": 0.0,
                "components": [], "alternatives": [], "is_external": False,
                "reason": "CRI historic model not built (run training/build_cri_historic_model.py)."}
    med = {el: sorted(x.get(el, 0.0) for x in metallic)[len(metallic) // 2] for el in FEATURES}
    bandwidth = model.get("bandwidth") or {el: SCALE_FLOOR[el] * BANDWIDTH_INFLATE for el in FEATURES}
    scores, nearest = {}, {}
    for cls, c in classes.items():
        ll, near = _class_score(metallic, c, bandwidth)
        scores[cls] = ll + _location_prior(model, cls, location, location_prior_weight)
        nearest[cls] = near
    best = max(scores.values())
    exps = {k: math.exp(v - best) for k, v in scores.items()}
    z = sum(exps.values())
    post = sorted(((k, v / z) for k, v in exps.items()), key=lambda kv: -kv[1])
    top, top_p = post[0]
    second_p = post[1][1] if len(post) > 1 else 0.0
    fe = med.get("Fe", 100.0)
    if nearest[top] > OOD_L1_PCT + 0.6 * max(0.0, 100.0 - fe):
        decision, reason = "unknown", (f"Closest CRI family is {top}, but the composition differs from every "
                                       f"historic particle by {nearest[top]:.1f} wt% (metal basis).")
    elif top_p >= IDENTIFIED_MIN_P and top_p - second_p >= IDENTIFIED_MIN_MARGIN:
        decision, reason = "identified", f"Composition matches historic {top} particles (p={top_p:.2f})."
    elif top_p >= AMBIGUOUS_MIN_P:
        decision, reason = "ambiguous", f"Most similar to {top} (p={top_p:.2f}); {post[1][0]} also plausible (p={second_p:.2f})."
    else:
        decision, reason = "unknown", "No CRI family is clearly supported by the spectra."
    return {
        **base,
        "decision": decision,
        "family_code": top if decision in ("identified", "ambiguous") else "ABSTAIN",
        "class": top,
        "is_external": False,
        "confidence": _cap(top_p * (0.6 if decision == "unknown" else 1.0)),
        "probability": _cap(top_p),
        "nearest_reference_l1_pct": round(nearest[top], 2),
        "class_source": classes[top].get("source", "rules"),
        "historic_particles": classes[top].get("n_particles", 0),
        "alternatives": [{"family_code": k, "probability": _cap(v)} for k, v in post[1:4] if v >= 0.02],
        "components": rank_components(model, top, location) if decision != "unknown" else [],
        "median_metal_basis": {k: round(v, 2) for k, v in med.items() if v >= 0.05},
        "reason": reason,
    }
