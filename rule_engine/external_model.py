"""
rule_engine/external_model.py
=============================
Probable external source of a particle, learned from the "Probable external source" labels of
the historic CRI and CRIN analyst reports (vocabulary: rule_engine/external_sources.py).

Same method as the historic component ranking:

* priors per material class: rank-weighted (1 / (1 + 0.6 * rank)) counts of the external
  sources the analysts named, blended with the (class, location) counts
  (``w = n_location / (n_location + 5)``);
* a global prior (all classes) is mixed in with weight ``GLOBAL_WEIGHT`` so a class with few
  labelled particles still gets the sources typical for the workspace;
* re-ranked by composition: the prior of each source is multiplied by how close the particle is
  to the historic particles that carried that source (kernel on the metal-basis prototype).

The analyst's "no external source" ("--", "Nil", "N.A.") is reported as a share
(``no_external_share``), not ranked.

Models: rule_engine/knowledge/cri_external_model.json and
crin_engine/knowledge/crin_external_model.json, written by training/build_external_model.py.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional

from crin_engine.particle import FEATURES, _mean_term, spectrum_features
from rule_engine.external_sources import NO_EXTERNAL_SOURCE, display_name, is_no_external_source, parse_external_sources

ROOT = Path(__file__).resolve().parents[1]
MODEL_PATHS = {
    "cri": ROOT / "rule_engine" / "knowledge" / "cri_external_model.json",
    "crin": ROOT / "crin_engine" / "knowledge" / "crin_external_model.json",
}
GLOBAL_WEIGHT = 0.25           # mix of the workspace-wide prior into each class prior
LOCATION_PSEUDO = 5.0          # w = n_loc / (n_loc + LOCATION_PSEUDO)
COMPOSITION_WEIGHT = 1.0       # 0 = priors only
MAX_SHARE = 0.95
TOP_K = 5


def _median_proto(xs: List[Dict[str, float]]) -> Optional[Dict[str, float]]:
    if not xs:
        return None
    return {el: round(sorted(x.get(el, 0.0) for x in xs)[len(xs) // 2], 4) for el in FEATURES}


def metallic_features(spectra: Iterable[Dict[str, float]]) -> List[Dict[str, float]]:
    return [f["x"] for f in (spectrum_features(s) for s in spectra if s) if f["type"] == "metallic"]


def fit(rows: Iterable[Dict], spectra_by_site: Dict[str, List[Dict[str, float]]], bandwidth: Dict[str, float]) -> Dict:
    """rows: dicts with site_key, cls (material class / family code), location, external_source_raw."""
    pri: Dict[str, Counter] = defaultdict(Counter)
    pri_loc: Dict[str, Counter] = defaultdict(Counter)
    glob = Counter()
    protos: Dict[str, Dict[str, List[Dict]]] = defaultdict(lambda: defaultdict(list))
    n_labelled = 0
    for r in rows:
        text = r.get("external_source_raw") or ""
        cls = r.get("cls") or "UNLABELLED"
        loc = r.get("location") or "OTHER"
        srcs = parse_external_sources(text)["sources"]
        if not srcs and is_no_external_source(text):
            srcs = [NO_EXTERNAL_SOURCE]
        if not srcs:
            continue
        n_labelled += 1
        x = _median_proto(metallic_features(spectra_by_site.get(r["site_key"], [])))
        for rank, s in enumerate(srcs):
            w = 1.0 / (1.0 + 0.6 * rank)
            pri[cls][s] += w
            pri_loc[f"{cls}|{loc}"][s] += w
            glob[s] += w
            if x is not None and s != NO_EXTERNAL_SOURCE:
                protos[cls][s].append({"x": x, "w": round(w, 4)})
    return {
        "version": 1,
        "labelled_particles": n_labelled,
        "bandwidth": bandwidth,
        "global_prior": dict(glob),
        "priors": {k: dict(v) for k, v in pri.items()},
        "priors_by_location": {k: dict(v) for k, v in pri_loc.items()},
        "prototypes": {k: dict(v) for k, v in protos.items()},
    }


@lru_cache(maxsize=2)
def load(workspace: str) -> Dict:
    p = MODEL_PATHS[workspace]
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def _norm(c: Dict[str, float]) -> Dict[str, float]:
    t = sum(c.values())
    return {k: v / t for k, v in c.items()} if t else {}


def _scores(model: Dict, cls: Optional[str], location: str) -> Dict[str, float]:
    g = _norm(model.get("global_prior", {}))
    c = _norm(model.get("priors", {}).get(cls or "", {}))
    base = {k: (1 - GLOBAL_WEIGHT) * c.get(k, 0.0) + GLOBAL_WEIGHT * g.get(k, 0.0) for k in set(g) | set(c)} if c else dict(g)
    loc = model.get("priors_by_location", {}).get(f"{cls}|{location}", {})
    if loc:
        lt = sum(loc.values())
        w = lt / (lt + LOCATION_PSEUDO)
        ln = _norm(loc)
        base = {k: (1 - w) * base.get(k, 0.0) + w * ln.get(k, 0.0) for k in set(base) | set(ln)}
    return base


def _rerank(model: Dict, cls: Optional[str], scores: Dict[str, float], xs: List[Dict[str, float]]) -> Dict[str, float]:
    protos = (model.get("prototypes") or {}).get(cls or "") or {}
    bw = model.get("bandwidth")
    if not xs or not protos or not bw or COMPOSITION_WEIGHT <= 0:
        return scores
    ll = {}
    for s in scores:
        ps = protos.get(s)
        if not ps:
            continue
        ds = [(p["w"], _mean_term(xs, p["x"], bw)) for p in ps]
        mn = min(d for _, d in ds)
        ll[s] = -0.5 * mn + math.log(sum(w * math.exp(-0.5 * (d - mn)) for w, d in ds) / sum(w for w, _ in ds))
    if not ll:
        return scores
    floor, top = min(ll.values()) - 2.0, max(ll.values())
    raw = {s: max(1e-6, v) * math.exp(COMPOSITION_WEIGHT * (ll.get(s, floor) - top)) for s, v in scores.items()}
    k = sum(scores.values()) / (sum(raw.values()) or 1.0)
    return {s: v * k for s, v in raw.items()}


def predict(workspace: str, spectra: List[Dict[str, float]], cls: Optional[str], location: str = "OTHER",
            model: Optional[Dict] = None, top_k: int = TOP_K) -> Dict:
    """Ranked probable external sources for one particle of the given material class."""
    model = model if model is not None else load(workspace)
    if not model.get("global_prior"):
        return {"available": False, "sources": [], "noExternalShare": 0.0,
                "basis": "external-source model not built (training/build_external_model.py)"}
    scores = _scores(model, cls, location or "OTHER")
    none_share = scores.pop(NO_EXTERNAL_SOURCE, 0.0)
    total = sum(scores.values()) + none_share
    scores = _rerank(model, cls, scores, metallic_features(spectra))
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[:top_k]
    s_tot = sum(v for _, v in ranked) or 1.0
    support = Counter(model.get("priors", {}).get(cls or "", {}))
    return {
        "available": True,
        "materialClass": cls,
        "sources": [{"id": s, "name": display_name(s), "share": round(min(MAX_SHARE, v / s_tot), 3),
                     "historicSupport": round(support.get(s, 0.0), 2)} for s, v in ranked],
        "noExternalShare": round(min(MAX_SHARE, none_share / total), 3) if total else 0.0,
        "basis": ("historic analyst reports for this material" if support
                  else "historic analyst reports (all materials; none for this material)"),
        "labelledParticles": model.get("labelled_particles", 0),
    }
