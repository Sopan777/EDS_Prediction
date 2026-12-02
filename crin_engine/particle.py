"""
crin_engine/particle.py
=======================
Particle-level CRIN prediction learned from the analysts' historic EDS reports.

Why a particle model: an analyst labels a *particle* (chemistry + ordered
list of probable injector sources) after looking at all of its spectra. The
spectrum-level rule engine (crin_engine/scoring.py) ranks components by
fingerprint distance, but components made from the same steel (e.g. injector
body, magnet core, magnet sleeve, armature plate are all "Cr-Mn steel") cannot
be separated by EDS. The analysts resolve that with experience, which is
recorded in the historic reports. This module reproduces it:

  1. Spectrum typing   organic / oxide-refractory / metallic / too little signal
  2. Material class    robust per-class model of metal-basis composition fitted
                       on historic spectra (median + robust spread per element),
                       with rule bands from material_families.json for classes
                       that have too few historic particles.
  3. Particle pooling  log-likelihoods averaged over the particle's spectra.
  4. Abstention        out-of-distribution or low-margin particles are reported
                       as unknown / ambiguous instead of forced.
  5. Components        ordered by how analysts listed sources for that material
                       class (and particle location) in the historic reports.

The model file is crin_engine/knowledge/crin_historic_model.json, written by
training/build_crin_historic_model.py.
"""
from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from crin_engine.material_families import normalize_crin_spectrum
from crin_engine.historic_labels import NO_INJECTOR_SOURCE, is_explicit_no_source, normalize_location

NO_SOURCE_NAME = "No direct injector source (external / process contamination)"

MODEL_PATH = Path(__file__).resolve().parent / "knowledge" / "crin_historic_model.json"
FAMILIES_PATH = Path(__file__).resolve().parent / "knowledge" / "material_families.json"
COMPONENTS_PATH = Path(__file__).resolve().parent / "knowledge" / "injector_components.json"

# Metal-basis features (wt%) and raw C/O (wt%) used by the class model.
FEATURES = ["Fe", "Cr", "Mn", "Si", "Mo", "Ni", "W", "V", "Cu", "Sn", "Zn", "Al", "Ti", "S", "P", "Pb", "Co"]
# Minimum spread per feature (EDS repeatability on a particle surface).
SCALE_FLOOR = {
    "Fe": 1.2, "Cr": 0.15, "Mn": 0.15, "Si": 0.15, "Mo": 0.2, "Ni": 0.3, "W": 0.6, "V": 0.3,
    "Cu": 0.4, "Sn": 0.6, "Zn": 0.5, "Al": 0.3, "Ti": 0.25, "S": 0.15, "P": 0.08, "Pb": 0.3, "Co": 0.3,
}
WEIGHT = {"Fe": 0.35}
TERM_CAP = 16.0            # squared z where the robust (log) regime starts
OOD_L1_PCT = 12.0          # metal-basis L1 distance (wt%) to the nearest prototype above this -> fits no class
COATING_ELEMENTS = ("Zn",)  # measured on a steel particle these are surface coating, not bulk
MIN_PARTICLES_DATA = 15    # below this a class also gets a rule-band prototype (if any)
# Hyperparameters chosen by training/tune_crin_particle_model.py (complaint-grouped
# 5-fold CV; all 27 tried settings scored within 84-90 % family accuracy).
BANDWIDTH_INFLATE = 1.8    # kernel width = inflate * max(floor, typical within-particle spread)
TEMPER = 0.5               # likelihood tempering (element terms are correlated)
LOCATION_PRIOR_WEIGHT = 0.5  # exponent on the location/class prior (0 = ignore location)
LOCATION_ALPHA = 15.0        # pseudo-counts pulling the location prior toward the global prior
IDENTIFIED_MIN_P = 0.70
IDENTIFIED_MIN_MARGIN = 0.35
AMBIGUOUS_MIN_P = 0.45
MAX_SHARE = 0.95             # a within-class component share is never reported as certain
# Within-class component re-ranking by composition (component_prototypes); chosen by
# complaint-grouped 5-fold CV in training/tune_crin_particle_model.py. 0 = priors only.
COMPONENT_COMPOSITION_WEIGHT = 1.0
# Locations whose own class/component counts are not used as a prior: they fall back to the
# pooled "OTHER" bucket. Until the location-code fix in historic_labels.normalize_location these
# codes were turned into OTHER at prediction time, and the complaint-grouped CV is better that way
# (family 0.896 vs 0.884 with their own buckets). Live uploads now get the same behaviour.
POOLED_PRIOR_LOCATIONS = frozenset({"NB_SEAT", "Z_HOLE", "O_RING_AREA", "UNKNOWN"})


def _prior_location(location: str) -> str:
    return "OTHER" if location in POOLED_PRIOR_LOCATIONS else location


@dataclass(frozen=True)
class CrinParticleParams:
    """Rule-set overrides for the particle model.

    ``predict_crin_particle(params=None)`` keeps the shipped code path
    exactly; a params object only changes the fields it carries.

    family_components: ((family_code, (supported ids...), (low-prior ids...)), ...)
    """

    location_prior_weight: float = LOCATION_PRIOR_WEIGHT
    identified_min_p: float = IDENTIFIED_MIN_P
    identified_min_margin: float = IDENTIFIED_MIN_MARGIN
    ambiguous_min_p: float = AMBIGUOUS_MIN_P
    ood_l1_pct: float = OOD_L1_PCT
    enabled_classes: Optional[frozenset] = None
    family_components: Optional[Tuple] = None

    def tiers_for(self, family_code: str) -> Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]]:
        for fid, sup, low in (self.family_components or ()):
            if fid == family_code:
                return tuple(sup), tuple(low)
        return None

# Material classes: label, grade hint, family code, external (non-injector) flag
CLASS_INFO: Dict[str, Dict] = {
    "CR_MN_CASE": {"family_code": "CRIN-F4", "label": "Cr-Mn Steel (case-hardening / structural)", "grade": "16MnCr5 / 16MnCrS5 class"},
    "FREE_CUTTING": {"family_code": "CRIN-F1c", "label": "Free-Cutting Mn Steel (ETG 100 / ~1.5 Mn)", "grade": "ETG 100 / Resulphurised steel"},
    "PLAIN_CARBON": {"family_code": "CRIN-F1a", "label": "Plain Carbon Steel", "grade": "C45 / C60"},
    "LEADED_STEEL": {"family_code": "CRIN-F1b", "label": "Leaded Free-Cutting Steel", "grade": "11SMnPb30 / C45Pb"},
    "CR_BEARING": {"family_code": "CRIN-F2", "label": "Cr Bearing Steel", "grade": "100Cr6 / Sl2 B1"},
    "TOOL_HSS": {"family_code": "CRIN-F3", "label": "Tool / High-Speed Steel", "grade": "Sl2b17 (S6-5-2)"},
    "SI_CR_SPRING": {"family_code": "CRIN-F6", "label": "Si-Cr Spring Steel", "grade": "VDSiCr"},
    "CR_NI_STAINLESS": {"family_code": "CRIN-F7", "label": "Stainless / Cr-Ni Steel", "grade": "SS 302/304 / 316"},
    "COPPER_ALLOY": {"family_code": "CRIN-F8", "label": "Copper / Cu-Sn Bronze", "grade": "CuSn6 / CuSn8 / Brass"},
    "TIN_ALLOY": {"family_code": "CRIN-F9", "label": "Tin-base Alloy / Solder", "grade": "Sn / Sn-Cu"},
    "IRON": {"family_code": "CRIN-F12", "label": "Pure / Soft-Magnetic Iron", "grade": "Fe (Magnet core material)"},
    "ORGANIC": {"family_code": "CRIN-F10", "label": "Non-metallic / Carbon-Organic", "grade": "Polymer / fibre / organic residue"},
    "CAST_IRON": {"family_code": "EXTERNAL", "label": "Cast Iron / Si-base Steel (non-injector)", "grade": "Cast iron", "external": True},
    "OXIDE_ABRASIVE": {"family_code": "EXTERNAL", "label": "Refractory / Oxide / Abrasive (non-injector)", "grade": "Al-Si-Mg-Ca oxides, SiC", "external": True},
    "ALUMINIUM": {"family_code": "EXTERNAL", "label": "Aluminium Alloy (non-injector)", "grade": "Al-Si alloy", "external": True},
    "TUNGSTEN": {"family_code": "EXTERNAL", "label": "Tungsten / Hard-metal (non-injector)", "grade": "W / WC", "external": True},
    "NICKEL": {"family_code": "EXTERNAL", "label": "Nickel / Ni plating (non-injector)", "grade": "Ni", "external": True},
    "ZINC": {"family_code": "EXTERNAL", "label": "Zinc flake / Zn coating (non-injector)", "grade": "Zn", "external": True},
}
# Dominant non-iron base metal -> class (decided before the steel classifier)
BASE_METAL_CLASS = {"Cu": "COPPER_ALLOY", "Al": "ALUMINIUM", "Sn": "TIN_ALLOY", "Ni": "NICKEL",
                    "W": "TUNGSTEN", "Zn": "ZINC", "Ti": "OXIDE_ABRASIVE"}
FE_BASE_EXCLUDED = set(BASE_METAL_CLASS.values())
# Rule-band fallback: chemistry class -> family in material_families.json
CLASS_TO_RULE_FAMILY = {
    "LEADED_STEEL": "CRIN-F1b", "TIN_ALLOY": "CRIN-F9", "SI_CR_SPRING": "CRIN-F6",
    "CR_BEARING": "CRIN-F2", "COPPER_ALLOY": "CRIN-F8",
}
# Hand-written fallbacks for classes without rule bands
FALLBACK_BANDS = {
    "IRON": {"Fe": (99.6, 0.6)},
    "TUNGSTEN": {"W": (95.0, 6.0), "Fe": (2.0, 3.0)},
    "NICKEL": {"Ni": (95.0, 6.0), "Fe": (2.0, 3.0)},
}
METALLIC_EXCLUDED = {"ORGANIC"}

_OXIDE_FORMERS = ("Al", "Si", "Ti", "Ca", "Mg", "K", "Na", "Zr", "Ba", "Sr")
_METALS = ("Fe", "Cr", "Ni", "Cu", "Sn", "Zn", "Mn", "W", "Mo", "Pb", "Co", "V", "Ag", "Au")


# ---------------------------------------------------------------------------
# Spectrum features
# ---------------------------------------------------------------------------
def spectrum_features(values: Dict[str, float]) -> Dict:
    metal_basis, metal_fraction, clamped = normalize_crin_spectrum(values)
    raw_total = sum(clamped.values()) or 1.0
    c = clamped.get("C", 0.0) * 100.0 / raw_total
    o = clamped.get("O", 0.0) * 100.0 / raw_total
    metals = sum(clamped.get(e, 0.0) for e in _METALS) * 100.0 / raw_total
    oxide = sum(clamped.get(e, 0.0) for e in _OXIDE_FORMERS) * 100.0 / raw_total
    ceramic = sum(clamped.get(e, 0.0) for e in ("Al", "Si", "Ti", "Mg", "Zr")) * 100.0 / raw_total
    si = clamped.get("Si", 0.0) * 100.0 / raw_total
    if metals < 12.0 and (c + o) > 40.0:
        if si >= 15.0 and c >= 30.0 and o < 12.0:
            stype = "oxide"          # SiC abrasive grit
        elif ceramic >= 5.0 and o >= 25.0:
            stype = "oxide"          # refractory / Al-Si-Mg oxides
        else:
            stype = "organic"        # polymer, fibre, carbonate residue
    elif metals + oxide < 8.0:
        stype = "insufficient"
    else:
        stype = "metallic"
    feats = {el: float(metal_basis.get(el, 0.0)) for el in FEATURES}
    return {"type": stype, "x": feats, "metal_fraction": metal_fraction, "C": c, "O": o,
            "metals": metals, "oxide": oxide}


# ---------------------------------------------------------------------------
# Model fitting (used by training/build_crin_historic_model.py and CV)
# ---------------------------------------------------------------------------
def _quantile(vals: List[float], q: float) -> float:
    if not vals:
        return 0.0
    s = sorted(vals)
    pos = q * (len(s) - 1)
    lo = int(math.floor(pos))
    hi = min(len(s) - 1, lo + 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def _rule_class_from_family(fam: Dict) -> Dict[str, List[float]]:
    out = {}
    for el, b in fam.get("element_bands", {}).items():
        if el not in FEATURES:
            continue
        lo, hi = float(b.get("min", 0.0)), float(b.get("max", 100.0))
        mean = float(b.get("mean", (lo + hi) / 2))
        out[el] = [mean, max(SCALE_FLOOR.get(el, 0.2), (hi - lo) / 4.0)]
    for el in FEATURES:
        if el not in out:
            # absent from the family spec -> expected ~0 (spread = data bandwidth)
            out[el] = [0.0, 0.0]
    return out


def fit_model(spectra_rows: Iterable[Dict], site_rows: Iterable[Dict]) -> Dict:
    """Fit class prototypes + component priors from historic rows.

    Each historic particle becomes one prototype (element-wise median of its
    metallic spectra). A class is the set of its prototypes, so a class can
    have several modes (e.g. 'cast iron / Si-base steel'). Classes with few
    historic particles get an extra prototype from the rule bands in
    material_families.json.

    spectra_rows: dicts with values, chemistry_class, site_key
    site_rows:    dicts with site_key, chemistry_class, components ('A|B|C'), location
    """
    per_particle: Dict[str, List[Dict]] = defaultdict(list)
    particle_class: Dict[str, str] = {}
    n_spec_class: Counter = Counter()
    for r in spectra_rows:
        cls = r.get("chemistry_class")
        if cls not in CLASS_INFO or cls in METALLIC_EXCLUDED:
            continue
        f = spectrum_features(r["values"])
        if f["type"] != "metallic":
            continue
        per_particle[r["site_key"]].append(f["x"])
        particle_class[r["site_key"]] = cls
        n_spec_class[cls] += 1

    # Typical within-particle spread per element (pooled over all particles)
    within: Dict[str, List[float]] = defaultdict(list)
    prototypes: Dict[str, List[Dict]] = defaultdict(list)
    for key, xs in per_particle.items():
        proto = {el: round(_quantile([x.get(el, 0.0) for x in xs], 0.5), 4) for el in FEATURES}
        prototypes[particle_class[key]].append({"x": proto, "n": len(xs), "site_key": key})
        if len(xs) >= 2:
            for el in FEATURES:
                vals = [x.get(el, 0.0) for x in xs]
                med = _quantile(vals, 0.5)
                within[el].append(_quantile([abs(v - med) for v in vals], 0.5) * 1.4826)
    bandwidth = {
        el: round(BANDWIDTH_INFLATE * max(SCALE_FLOOR[el], _quantile(within.get(el, [0.0]), 0.75)), 4)
        for el in FEATURES
    }

    fams = json.loads(FAMILIES_PATH.read_text(encoding="utf-8")).get("families", {})
    classes: Dict[str, Dict] = {}
    for cls in CLASS_INFO:
        if cls in METALLIC_EXCLUDED:
            continue
        protos = [{"x": p["x"]} for p in prototypes.get(cls, [])]
        n_part = len(protos)
        source = "historic"
        if n_part < MIN_PARTICLES_DATA:
            rule = None
            if cls in CLASS_TO_RULE_FAMILY and CLASS_TO_RULE_FAMILY[cls] in fams:
                rule = _rule_class_from_family(fams[CLASS_TO_RULE_FAMILY[cls]])
            elif cls in FALLBACK_BANDS:
                rule = {el: [0.0, 0.0] for el in FEATURES}
                for el, (m, s) in FALLBACK_BANDS[cls].items():
                    rule[el] = [m, s]
            if rule:
                protos.append({"x": {el: rule[el][0] for el in FEATURES},
                               "h": {el: max(bandwidth[el], rule[el][1]) for el in FEATURES},
                               "rule": True})
                source = "historic+rules" if n_part else "rules"
        if not protos:
            continue
        classes[cls] = {"prototypes": protos, "n_spectra": n_spec_class.get(cls, 0),
                        "n_particles": n_part, "source": source}

    # Class priors from particle counts (square-root flattened) and by location
    site_rows = list(site_rows)
    cls_count = Counter(r["chemistry_class"] for r in site_rows if r["chemistry_class"] in CLASS_INFO)
    loc_count: Dict[str, Counter] = defaultdict(Counter)
    for r in site_rows:
        if r["chemistry_class"] in CLASS_INFO:
            loc_count[r.get("location") or "UNKNOWN"][r["chemistry_class"]] += 1

    # Component priors: rank-weighted, per class and per (class, location)
    comp_cls: Dict[str, Counter] = defaultdict(Counter)
    comp_cls_loc: Dict[str, Counter] = defaultdict(Counter)
    for r in site_rows:
        comps = [c for c in (r.get("components") or "").split("|") if c]
        cls = r.get("chemistry_class")
        if cls not in CLASS_INFO:
            continue
        if not comps and is_explicit_no_source(r.get("injector_source_raw", "")):
            comps = [NO_INJECTOR_SOURCE]
        if not comps:
            continue
        for rank, c in enumerate(comps):
            w = 1.0 / (1.0 + 0.6 * rank)
            comp_cls[cls][c] += w
            comp_cls_loc[f"{cls}|{r.get('location') or 'UNKNOWN'}"][c] += w

    # Per (class, component) particle prototypes for the within-class composition re-rank
    comp_protos: Dict[str, Dict[str, List[Dict]]] = defaultdict(lambda: defaultdict(list))
    proto_of = {p["site_key"]: p["x"] for ps in prototypes.values() for p in ps}
    for r in site_rows:
        x = proto_of.get(r["site_key"])
        comps = [c for c in (r.get("components") or "").split("|") if c and c != NO_INJECTOR_SOURCE]
        if x is None or not comps or r.get("chemistry_class") not in CLASS_INFO:
            continue
        for rank, c in enumerate(comps):
            comp_protos[r["chemistry_class"]][c].append({"x": x, "w": round(1.0 / (1.0 + 0.6 * rank), 4)})

    return {
        "version": 3,
        "component_prototypes": {k: dict(v) for k, v in comp_protos.items()},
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
# Inference
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def load_model() -> Dict:
    if not MODEL_PATH.exists():
        return {}
    return json.loads(MODEL_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _component_names() -> Dict[str, str]:
    try:
        kb = json.loads(COMPONENTS_PATH.read_text(encoding="utf-8"))
        comps = kb.get("components", kb)
        return {cid: c.get("display_name", cid) for cid, c in comps.items()}
    except Exception:
        return {}


@lru_cache(maxsize=1)
def _family_components() -> Dict[str, List[str]]:
    fams = json.loads(FAMILIES_PATH.read_text(encoding="utf-8")).get("families", {})
    return {fid: f.get("components", []) for fid, f in fams.items()}


_WSUM = sum(WEIGHT.get(el, 1.0) for el in FEATURES)


def _robust(t: float) -> float:
    """Soft cap on a squared z: quadratic near the prototype, logarithmic far away.
    Keeps one contaminated element from dominating while still separating
    e.g. an Al alloy from a steel."""
    return t if t <= TERM_CAP else TERM_CAP * (1.0 + math.log(t / TERM_CAP))


def _mean_term(xs: List[Dict[str, float]], proto: Dict[str, float], h: Dict[str, float]) -> float:
    """Mean (over spectra) weighted, robust squared z-distance to one prototype."""
    tot = 0.0
    for x in xs:
        s = 0.0
        for el in FEATURES:
            t = ((x.get(el, 0.0) - proto[el]) / h[el]) ** 2
            s += WEIGHT.get(el, 1.0) * _robust(t)
        tot += s / _WSUM
    return tot / len(xs)


def _l1(xs: List[Dict[str, float]], proto: Dict[str, float]) -> float:
    vals = sorted(sum(abs(x.get(el, 0.0) - proto[el]) for el in FEATURES) for x in xs)
    return vals[len(vals) // 2]


def _class_score(xs: List[Dict[str, float]], cls_model: Dict, bandwidth: Dict[str, float]):
    """log mean-kernel density of the particle under one class, plus nearest-prototype distance."""
    m = len(xs)
    sharp = min(3.0, math.sqrt(m))  # several consistent spectra = more evidence
    logs = []
    nearest = float("inf")
    for p in cls_model["prototypes"]:
        h = p.get("h", bandwidth)
        d = _mean_term(xs, p["x"], h)
        nearest = min(nearest, _l1(xs, p["x"]))
        norm = sum(WEIGHT.get(el, 1.0) * math.log(h[el]) for el in FEATURES) / _WSUM
        # Tempered Gaussian kernel: element terms are correlated (Fe balances
        # the alloy elements), so the full likelihood would be over-confident.
        logs.append(TEMPER * sharp * _WSUM * (-0.5 * d - norm))
    mx = max(logs)
    lse = mx + math.log(sum(math.exp(v - mx) for v in logs) / len(logs))
    return lse, nearest


def _location_prior(model: Dict, cls: str, location: str, weight: Optional[float] = None) -> float:
    weight = LOCATION_PRIOR_WEIGHT if weight is None else weight
    counts = model.get("class_counts", {})
    total = sum(counts.values()) or 1
    k = max(1, len(CLASS_INFO))
    p_global = (counts.get(cls, 0) + 1.0) / (total + k)
    loc_counts = model.get("location_class_counts", {}).get(_prior_location(location), {})
    n_loc = sum(loc_counts.values())
    p = (loc_counts.get(cls, 0) + LOCATION_ALPHA * p_global) / (n_loc + LOCATION_ALPHA)
    # Flattened and floored: a material never reported at this location so far
    # must still win when its composition is clearly better.
    return weight * max(math.log(p), math.log(p_global) - 1.5)


def _component_prior_scores(model: Dict, cls: str, location: str) -> Dict[str, float]:
    """Historic analyst prior per component for a class, blended with the (class, location) prior."""
    pri = model.get("component_priors", {}).get(cls, {})
    loc_pri = model.get("component_priors_by_location", {}).get(f"{cls}|{_prior_location(location)}", {})
    total = sum(pri.values())
    scores = {c: v / max(1e-9, total) for c, v in pri.items()}
    if loc_pri:
        lt = sum(loc_pri.values())
        w = lt / (lt + 5.0)
        for c in list(scores) + [c for c in loc_pri if c not in scores]:  # fixed order: ties keep it
            scores[c] = (1 - w) * scores.get(c, 0.0) + w * loc_pri.get(c, 0.0) / lt
    return scores


def no_direct_source_share(model: Dict, cls: Optional[str], location: str) -> float:
    """Share of historic particles of this class (and location) whose analyst named no injector source."""
    if not cls:
        return 0.0
    s = _component_prior_scores(model, cls, location)
    tot = sum(s.values())
    return round(min(MAX_SHARE, s.get(NO_INJECTOR_SOURCE, 0.0) / tot), 3) if tot else 0.0


def _composition_rerank(model: Dict, cls: str, scores: Dict[str, float],
                        xs: Optional[List[Dict[str, float]]], weight: Optional[float] = None) -> Dict[str, float]:
    """Re-weight the component priors by how close the particle is to the historic
    particles of each component within the class (component_prototypes).

    score = prior * exp(COMPONENT_COMPOSITION_WEIGHT * log-kernel-density); components
    without prototypes get the lowest density seen minus a margin. Returns scores
    renormalised to the input total, so shares stay a within-class distribution.
    """
    protos = (model.get("component_prototypes") or {}).get(cls) or {}
    weight = COMPONENT_COMPOSITION_WEIGHT if weight is None else weight
    if not xs or not protos or weight <= 0 or not scores:
        return scores
    bw = model.get("bandwidth") or {el: SCALE_FLOOR[el] * BANDWIDTH_INFLATE for el in FEATURES}
    ll = {}
    for c in scores:
        ps = protos.get(c)
        if not ps:
            continue
        ds = [(p["w"], _mean_term(xs, p["x"], bw)) for p in ps]
        mn = min(d for _, d in ds)
        dens = sum(w * math.exp(-0.5 * (d - mn)) for w, d in ds) / sum(w for w, _ in ds)
        ll[c] = -0.5 * mn + math.log(dens)
    if not ll:
        return scores
    floor = min(ll.values()) - 2.0
    top = max(ll.values())
    raw = {c: max(1e-6, v) * math.exp(weight * (ll.get(c, floor) - top))
           for c, v in scores.items()}
    k = sum(scores.values()) / (sum(raw.values()) or 1.0)
    return {c: v * k for c, v in raw.items()}


def _rank_components(model: Dict, cls: str, location: str, top_k: int = 6,
                     tiers: Optional[Tuple[Tuple[str, ...], Tuple[str, ...]]] = None,
                     xs: Optional[List[Dict[str, float]]] = None) -> List[Dict]:
    """Components for a material class, ordered by historic analyst priors.

    ``tiers`` (from a rule set) = (supported ids, low-prior ids): only those
    components are listed, supported first (by prior), then low-prior marked
    "low prior (no historic support)". ``None`` is the shipped behaviour.
    """
    if tiers is not None:
        return _rank_components_tiered(model, cls, location, top_k, tiers, xs=xs)
    names = _component_names()
    scores = _component_prior_scores(model, cls, location)
    support = dict(model.get("component_priors", {}).get(cls, {}))
    if not scores:
        fam = CLASS_INFO.get(cls, {}).get("family_code", "")
        for i, c in enumerate(_family_components().get(fam, [])):
            scores[c] = 1.0 / (2.0 + i)
            support[c] = 0.0
    # "No direct injector source" (the analyst wrote Nil) is reported separately
    # (no_direct_source_share), not ranked as a part: ranked, it took a top-3 slot
    # in 49 of 299 labelled CV particles where the analyst did name a part.
    scores.pop(NO_INJECTOR_SOURCE, None)
    scores = _composition_rerank(model, cls, scores, xs)
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])[:top_k]
    s_tot = sum(v for _, v in ranked) or 1.0
    return [
        {
            "component_id": c,
            "display_name": NO_SOURCE_NAME if c == NO_INJECTOR_SOURCE else names.get(c, c.replace("_", " ").title()),
            # capped: a share is a within-class distribution, never a certainty
            "share": min(MAX_SHARE, round(v / s_tot, 3)),
            "historic_support": round(support.get(c, 0.0), 2),
            "basis": "historic analyst reports" if support.get(c, 0.0) > 0 else "material family membership (no historic cases)",
        }
        for c, v in ranked
    ]


def _rank_components_tiered(model: Dict, cls: str, location: str, top_k: int,
                            tiers: Tuple[Tuple[str, ...], Tuple[str, ...]],
                            xs: Optional[List[Dict[str, float]]] = None) -> List[Dict]:
    """Rule-set tiers: the listed components only (a rule set may list NO_INJECTOR_SOURCE explicitly)."""
    supported, low_prior = list(tiers[0]), [c for c in tiers[1] if c not in tiers[0]]
    names = _component_names()
    pri = model.get("component_priors", {}).get(cls, {})
    scores = _component_prior_scores(model, cls, location)
    sup_scores = _composition_rerank(model, cls, {c: scores[c] for c in supported if c in scores}, xs)
    scores = {**scores, **sup_scores}
    # supported tier: by historic prior, ties keep the rule set's order
    sup_sorted = sorted(supported, key=lambda c: (-scores.get(c, 0.0), supported.index(c)))
    ordered = [(c, scores.get(c, 0.0), False) for c in sup_sorted] + [(c, 0.0, True) for c in low_prior]
    ordered = ordered[:top_k]
    s_tot = sum(v for _, v, _ in ordered) or 1.0
    out = []
    for c, v, low in ordered:
        sup = float(pri.get(c, 0.0))
        out.append({
            "component_id": c,
            "display_name": NO_SOURCE_NAME if c == NO_INJECTOR_SOURCE else names.get(c, c.replace("_", " ").title()),
            "share": min(MAX_SHARE, round(v / s_tot, 3)),
            "historic_support": round(sup, 2),
            "basis": ("low prior (no historic support)" if low else
                      "historic analyst reports" if sup > 0 else "material family membership (no historic cases)"),
        })
    return out


def predict_crin_particle(
    spectra: List[Dict[str, float]],
    location_hint: Optional[str] = None,
    model: Optional[Dict] = None,
    params: Optional[CrinParticleParams] = None,
) -> Dict:
    """Predict material class and probable injector components for one particle.

    ``params`` carries rule-set overrides (enabled classes, location prior
    weight, decision thresholds, OOD distance, component tiers). With
    ``params=None`` the shipped behaviour is unchanged.
    """
    model = model or load_model()
    prm = params or CrinParticleParams()

    def tiers_of(cls_name: str):
        return prm.tiers_for(CLASS_INFO[cls_name]["family_code"]) if params is not None else None
    location = normalize_location(location_hint) if location_hint else "UNKNOWN"
    feats = [spectrum_features(s) for s in spectra if s]
    types = Counter(f["type"] for f in feats)
    n = len(feats)
    result = {
        "location": location, "n_spectra": n, "spectrum_types": dict(types),
        "model_available": bool(model.get("classes")),
    }

    if n == 0:
        return {**result, "decision": "insufficient_data", "class": None, "family_code": "UNKNOWN",
                "label": "No spectra", "confidence": 0.0, "components": [], "is_external": False,
                "alternatives": [], "reason": "No spectra supplied."}

    metallic = [f for f in feats if f["type"] == "metallic"]
    nonmetal_share = (types.get("organic", 0) + types.get("oxide", 0)) / n

    # Non-metallic particles: organic vs oxide/refractory
    if not metallic or (nonmetal_share >= 0.6):
        if types.get("insufficient", 0) == n:
            return {**result, "decision": "insufficient_data", "class": None, "family_code": "UNKNOWN",
                    "label": "Insufficient signal", "confidence": 0.0, "components": [],
                    "is_external": False, "alternatives": [],
                    "reason": "All spectra have too little elemental signal for a material decision."}
        cls = "OXIDE_ABRASIVE" if types.get("oxide", 0) > types.get("organic", 0) else "ORGANIC"
        info = CLASS_INFO[cls]
        conf = round(min(0.9, 0.55 + 0.35 * max(types.get("oxide", 0), types.get("organic", 0)) / n), 3)
        return {**result, "decision": "identified", "class": cls, "family_code": info["family_code"],
                "label": info["label"], "grade": info["grade"], "confidence": conf,
                "is_external": bool(info.get("external")),
                "components": _rank_components(model, cls, location, tiers=tiers_of(cls)) if not info.get("external") else [],
                "no_direct_source_share": no_direct_source_share(model, cls, location),
                "alternatives": [],
                "reason": ("Spectra are dominated by C/O with little metal: non-metallic particle."
                           if cls == "ORGANIC" else
                           "Spectra are dominated by O with Al/Si/Mg/Ca: refractory / oxide particle, not an injector material.")}

    classes = model.get("classes", {})
    if not classes:
        return {**result, "decision": "unknown", "class": None, "family_code": "UNKNOWN",
                "label": "Historic model not built", "confidence": 0.0, "components": [],
                "is_external": False, "alternatives": [],
                "reason": "crin_historic_model.json missing; run training/build_crin_historic_model.py."}

    # Base-metal gate: decide the matrix metal first (median over spectra)
    xs = [f["x"] for f in metallic]
    med = {el: sorted(x.get(el, 0.0) for x in xs)[len(xs) // 2] for el in FEATURES}
    base_el = max(("Fe",) + tuple(BASE_METAL_CLASS), key=lambda e: med.get(e, 0.0))
    forced_reason = ""
    coating_note = ""
    if base_el != "Fe" and med.get(base_el, 0.0) >= 40.0:
        forced = BASE_METAL_CLASS[base_el]
        forced_reason = (f"Matrix metal is {base_el} ({med[base_el]:.0f} wt% metal basis), not iron: "
                         f"{CLASS_INFO[forced]['label']}.")
        candidates = {forced: classes.get(forced, {"prototypes": [{"x": med}], "n_particles": 0, "source": "rules"})}
    else:
        candidates = {k: v for k, v in classes.items() if k not in FE_BASE_EXCLUDED}
        if prm.enabled_classes is not None:
            candidates = {k: v for k, v in candidates.items() if k in prm.enabled_classes} or candidates
        # Zn on a steel particle is surface coating / pick-up: score the substrate
        zn = med.get("Zn", 0.0)
        if zn > 0.8:
            coating_note = f" Zn {zn:.1f}% treated as surface coating and removed before matching."
            stripped = []
            for x in xs:
                rest = 100.0 - x.get("Zn", 0.0)
                stripped.append({el: (0.0 if el == "Zn" else x.get(el, 0.0) * 100.0 / max(1.0, rest)) for el in FEATURES})
            xs = stripped

    bandwidth = model.get("bandwidth") or {el: SCALE_FLOOR[el] * BANDWIDTH_INFLATE for el in FEATURES}
    scores, nearest = {}, {}
    for cls, c in candidates.items():
        ll, near = _class_score(xs, c, bandwidth)
        scores[cls] = ll + _location_prior(model, cls, location, prm.location_prior_weight)
        nearest[cls] = near
    best = max(scores.values())
    exps = {k: math.exp(v - best) for k, v in scores.items()}
    z = sum(exps.values())
    post = sorted(((k, v / z) for k, v in exps.items()), key=lambda kv: -kv[1])
    top_cls, top_p = post[0]
    second_p = post[1][1] if len(post) > 1 else 0.0
    fit = nearest[top_cls]
    info = CLASS_INFO[top_cls]

    if forced_reason:
        decision = "identified"
        top_p = max(top_p, 0.85)
        reason = forced_reason
    elif fit > prm.ood_l1_pct + 0.6 * max(0.0, 100.0 - med.get(base_el, 100.0)):
        # high-alloy materials (HSS carbides vs matrix) scatter more between spectra
        decision = "unknown"
        reason = (f"Closest material class is {info['label']}, but the composition differs from every "
                  f"historic reference particle by {fit:.1f} wt% (metal basis). Treat as unknown / foreign material.")
    elif top_p >= prm.identified_min_p and (top_p - second_p) >= prm.identified_min_margin:
        decision = "identified"
        reason = f"Composition matches historic {info['label']} particles (p={top_p:.2f})."
    elif top_p >= prm.ambiguous_min_p:
        decision = "ambiguous"
        reason = (f"Most similar to {info['label']} (p={top_p:.2f}), but {CLASS_INFO[post[1][0]]['label']} "
                  f"is also plausible (p={second_p:.2f}).")
    else:
        decision = "unknown"
        reason = "No material class is clearly supported by the spectra."

    confidence = round(min(0.95, top_p) * (0.6 if decision == "unknown" else 1.0), 3)
    alternatives = [
        {"class": k, "family_code": CLASS_INFO[k]["family_code"], "label": CLASS_INFO[k]["label"],
         "probability": round(v, 3)}
        for k, v in post[1:4] if v >= 0.02
    ]
    components = [] if info.get("external") else _rank_components(model, top_cls, location, tiers=tiers_of(top_cls), xs=xs)
    if decision == "ambiguous" and len(post) > 1 and not CLASS_INFO[post[1][0]].get("external"):
        seen = {c["component_id"] for c in components}
        for c in _rank_components(model, post[1][0], location, top_k=3, tiers=tiers_of(post[1][0]), xs=xs):
            if c["component_id"] not in seen:
                c = dict(c, share=round(c["share"] * second_p, 3), basis=c["basis"] + " (alternative material)")
                components.append(c)

    return {
        **result,
        "decision": decision,
        "class": top_cls,
        "family_code": info["family_code"],
        "label": info["label"],
        "grade": info["grade"],
        "confidence": confidence,
        # posterior over the candidate classes; capped like confidence (one
        # forced base-metal class would otherwise report 1.0)
        "probability": round(min(0.95, top_p), 3),
        "fit_z2": round(fit, 2),
        "nearest_reference_l1_pct": round(fit, 2),
        "is_external": bool(info.get("external")),
        "class_source": candidates[top_cls].get("source", "rules"),
        "historic_particles": candidates[top_cls].get("n_particles", 0),
        "alternatives": alternatives,
        "components": components,
        "no_direct_source_share": 0.0 if info.get("external") else no_direct_source_share(model, top_cls, location),
        "median_metal_basis": {k: round(v, 2) for k, v in med.items() if v >= 0.05},
        "reason": reason + coating_note,
    }
