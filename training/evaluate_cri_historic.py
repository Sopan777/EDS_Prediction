"""
training/evaluate_cri_historic.py
=================================
Evaluate the CRI engines against the analysts' historic labels
(data/historic/cri_sites.csv + cri_spectra.jsonl, built by
training/build_cri_historic_dataset.py) under complaint-grouped k-fold CV
(design.md A.4, B.3).

Engines
-------
rule_engine     the shipped CRI path: rule_engine.scoring family decision
                (predict_particle / predict_spectrum) + fingerprint ranking
                (rule_engine.component_scoring.rank_components) on the pooled
                particle, exactly as services/prediction/engine.run_prediction
                computes its pooled result (no DB write).
historic_model  CRI particle model (rule_engine/historic_particle.py), fitted
                per fold on the other folds' complaints.
combined        rule-engine family + historic re-ranking of components (B.2).

The rule-engine reference data (materials.json, component_fingerprints.json)
comes from the component reference workbook, not from complaints, so it is a
fixed reference; ``leakage_check`` verifies that no evaluation spectrum is a
reference spectrum.

Particles from the raw reports in data/reports/ (``holdout=1``) never enter a
training fold; they are scored as a separate hold-out block.

Usage:  python training/evaluate_cri_historic.py [--folds 5] [--compare] [--ruleset file.json]
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from training.historic_metrics import (  # noqa: E402
    MIN_EVAL_SUPPORT, fold_of, per_component_recall, score_records,
)

DATA = ROOT / "data" / "historic"
OUT = DATA / "cri_validation.json"
WEAK_COMPONENTS = ("CRI_INJECTOR_BODY", "ARMATURE_PLATE", "ARMATURE_GUIDE", "VFK_SHIM")


def load(include_holdout: bool = True):
    sites = {}
    with open(DATA / "cri_sites.csv", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            if not include_holdout and r.get("holdout") == "1":
                continue
            sites[r["site_key"]] = r
    spectra: Dict[str, List[dict]] = defaultdict(list)
    with open(DATA / "cri_spectra.jsonl", encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            if r["site_key"] in sites:
                spectra[r["site_key"]].append(r)
    return sites, spectra


# ---------------------------------------------------------------------------
# rule_engine (unfixed shipped path)
# ---------------------------------------------------------------------------
def rule_engine_particle(spectra_rows: List[dict], location: str = "", kb=None, top_n: int = 30) -> Dict[str, Any]:
    """Pooled CRI prediction as run_prediction computes it, without persistence."""
    from rule_engine.component_scoring import rank_components
    from rule_engine.normalize import normalize_spectrum
    from rule_engine.scoring import Decision, get_knowledge_base, predict_particle, predict_spectrum

    # services.knowledge.kb.get_kb() returns this same singleton; calling the
    # rule_engine accessor directly keeps the harness free of Django.
    kb = kb or get_knowledge_base()
    specs = [dict(s["values"]) for s in spectra_rows]
    elements = sorted({e for s in specs for e in s})
    if len(specs) > 1:
        pred = predict_particle(specs, analysed_elements=elements, knowledge=kb)
    else:
        pred = predict_spectrum(specs[0], analysed_elements=elements, knowledge=kb)
    top = pred.top
    dec = pred.decision.value
    pooled: Dict[str, float] = {}
    for el in elements:
        vals = [s[el] for s in specs if el in s and s[el] is not None]
        if vals:
            pooled[el] = round(sum(vals) / len(vals), 2)
    norm = normalize_spectrum(pooled, analysed_elements=elements)
    if top and dec == Decision.IDENTIFIED.value:
        fam_ids = [top.family_id]
    elif dec == Decision.AMBIGUOUS.value:
        fam_ids = [f.family_id for f in pred.families]
    else:
        fam_ids = list(kb.families.keys())
    ranked = [c for c in rank_components(spectrum=norm, candidate_family_ids=fam_ids, top_n=top_n)
              if "hpp" not in c.display_name.lower()]
    family = top.family_id if (top and dec in (Decision.IDENTIFIED.value, Decision.AMBIGUOUS.value)) else "ABSTAIN"
    return {
        "family": family,
        "decision": dec,
        "family_ids": fam_ids,
        "compatibility": round(top.compatibility, 4) if top else 0.0,
        "components": [c.component_id for c in ranked],
        "component_compat": {c.component_id: round(c.compatibility, 4) for c in ranked},
        "pooled": pooled,
    }


def _truth(site: dict) -> Tuple[str, List[str]]:
    return site.get("family_code") or "", [c for c in (site.get("components") or "").split("|") if c]


def _record(key: str, site: dict, pred: Dict[str, Any], fold: Optional[int]) -> dict:
    fam, comps = _truth(site)
    return {
        "site_key": key, "report_id": site["report_id"], "fold": fold, "file": site.get("file", ""),
        "location": site.get("location", ""), "n_spectra": int(site.get("n_spectra") or 0),
        "truth_family": fam, "truth_components": comps,
        "pred_family": pred["family"], "pred_decision": pred.get("decision", ""),
        "pred_confidence": pred.get("compatibility", 0.0),
        "pred_components": pred["components"][:6],
        "component_compat": pred.get("component_compat", {}),
    }


def run_rule_engine(sites, spectra, k: int) -> List[dict]:
    recs = []
    for key, s in sites.items():
        sp = spectra.get(key)
        if not sp:
            continue
        pred = rule_engine_particle(sp, s.get("location", ""))
        recs.append(_record(key, s, pred, None if s.get("holdout") == "1" else fold_of(s["report_id"], k)))
    return recs


# ---------------------------------------------------------------------------
# leakage
# ---------------------------------------------------------------------------
def _sig(values: Dict[str, float]) -> str:
    items = sorted((k, round(float(v), 1)) for k, v in values.items() if float(v) > 0)
    return hashlib.sha1(repr(items).encode()).hexdigest()


def leakage_check(sites, spectra) -> Dict[str, Any]:
    """Hash reference spectra from the knowledge files against evaluation spectra."""
    ref = set()
    sources = []
    for path in (ROOT / "rule_engine" / "knowledge" / "component_fingerprints.json",
                 ROOT / "rule_engine" / "knowledge" / "materials.json"):
        if not path.exists():
            continue
        sources.append(str(path.relative_to(ROOT)))
        data = json.loads(path.read_text(encoding="utf-8"))

        def walk(o):
            if isinstance(o, dict):
                if "values" in o and isinstance(o["values"], dict):
                    try:
                        ref.add(_sig({k: float(v) for k, v in o["values"].items()}))
                    except (TypeError, ValueError):
                        pass
                for v in o.values():
                    walk(v)
            elif isinstance(o, list):
                for v in o:
                    walk(v)
        walk(data)
    overlaps = []
    for key, rows in spectra.items():
        for r in rows:
            if _sig(r["values"]) in ref:
                overlaps.append(key)
                break
    return {
        "reference_spectra_hashed": len(ref),
        "sources": sources,
        "note": "knowledge files store per-component statistics; individual reference spectra are hashed where present",
        "overlapping_particles": sorted(set(overlaps)),
    }


# ---------------------------------------------------------------------------
def summarise(records: List[dict], engine: str) -> Dict[str, Any]:
    res = score_records(records, engine)
    res["split"] = "complaint_grouped"
    res["n_particles"] = len(records)
    return res


def evaluate(k: int = 5, compare: bool = False, ruleset_file: Optional[str] = None) -> Dict[str, Any]:
    sites, spectra = load(include_holdout=True)
    leak = leakage_check(sites, spectra)
    leaked = set(leak["overlapping_particles"])
    cv_sites = {key: s for key, s in sites.items() if s.get("holdout") != "1" and key not in leaked}
    ho_sites = {key: s for key, s in sites.items() if s.get("holdout") == "1"}

    base_cv = run_rule_engine(cv_sites, spectra, k)
    base_ho = run_rule_engine(ho_sites, spectra, k)

    build_log = json.loads((DATA / "cri_build_log.json").read_text(encoding="utf-8"))
    report: Dict[str, Any] = {
        "split": "complaint_grouped",
        "folds": k,
        "fold_function": "md5(report_id) % k (training/historic_metrics.fold_of)",
        "status": build_log.get("status", "partial"),
        "missing_inputs": build_log.get("missing_inputs", {}),
        "message": build_log.get("message", ""),
        "clean_counts": build_log.get("clean_counts", {}),
        "spectrum_outcomes": build_log.get("spectrum_outcomes", {}),
        "min_eval_support": MIN_EVAL_SUPPORT,
        "leakage_check": leak,
        "baseline": summarise(base_cv, "rule_engine"),
        "holdout_raw_reports": summarise(base_ho, "rule_engine") | {
            "complaints": sorted({r["report_id"] for r in base_ho}),
        },
        "records": {"rule_engine": base_cv + base_ho},
    }
    if compare:
        from training.cri_engine_compare import compare_engines  # task 5.4
        report.update(compare_engines(cv_sites, ho_sites, spectra, k, base_cv, base_ho, ruleset_file))
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--compare", action="store_true", help="also run historic_model and combined (B.3)")
    ap.add_argument("--ruleset", help="score a candidate rule-set JSON before saving it")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    rep = evaluate(a.folds, a.compare, a.ruleset)
    Path(a.out).write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
    brief = {k: v for k, v in rep.items() if k not in ("records", "leakage_check")}
    print(json.dumps(brief, indent=1, ensure_ascii=False)[:6000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
