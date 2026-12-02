"""
training/build_crin_historic_model.py
=====================================
Fit the CRIN particle model (crin_engine/particle.py) on the historic dataset
and validate it with complaint-grouped K-fold cross-validation, so no
complaint ever contributes to both training and test data.

Inputs : data/historic/crin_sites.csv, data/historic/crin_spectra.jsonl
Outputs: crin_engine/knowledge/crin_historic_model.json   (fit on all data)
         data/historic/crin_validation.json               (CV + baseline metrics)

Usage:   python training/build_crin_historic_model.py [--folds 5] [--no-baseline]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crin_engine import particle as P  # noqa: E402
from training.evaluate_crin_historic import load, score, predict_particle_current  # noqa: E402

OUT_MODEL = P.MODEL_PATH
OUT_VAL = ROOT / "data" / "historic" / "crin_validation.json"


def fold_of(report_id: str, k: int) -> int:
    return int(hashlib.md5(report_id.encode()).hexdigest(), 16) % k


def fit(sites, spectra, keys):
    keys = list(dict.fromkeys(keys))  # keep the given order: the fit must not depend on hash seeds
    sp_rows = [s for k in keys for s in spectra.get(k, [])]
    site_rows = [sites[k] for k in keys]
    return P.fit_model(sp_rows, site_rows)


def cross_validate(sites, spectra, k: int):
    preds = {}
    for fold in range(k):
        train = [key for key, s in sites.items() if fold_of(s["report_id"], k) != fold]
        test = [key for key, s in sites.items() if fold_of(s["report_id"], k) == fold]
        model = fit(sites, spectra, train)
        for key in test:
            sp = spectra.get(key, [])
            if not sp:
                continue
            res = P.predict_crin_particle([s["values"] for s in sp], sites[key]["location"], model=model)
            preds[key] = res

    def fn(sp, location, _cache=preds):
        key = sp[0]["site_key"]
        res = _cache[key]
        fam = res["family_code"]
        if res["decision"] in ("insufficient_data", "unknown"):
            fam = "ABSTAIN"
        if res.get("is_external"):
            fam = "EXTERNAL"
        return fam, [c["component_id"] for c in res["components"]]

    return score(fn, sites, spectra, engine=f"historic_particle_model_cv{k}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--no-baseline", action="store_true")
    a = ap.parse_args()

    sites, spectra = load()
    cv = cross_validate(sites, spectra, a.folds)
    model = fit(sites, spectra, list(sites))
    OUT_MODEL.write_text(json.dumps(model, indent=1), encoding="utf-8")
    P.load_model.cache_clear()

    report = {"cross_validation": cv,
              "model_classes": {k: {kk: v[kk] for kk in ("n_particles", "n_spectra", "source")}
                                for k, v in model["classes"].items()}}
    if not a.no_baseline:
        report["baseline_rule_engine"] = score(predict_particle_current, sites, spectra, engine="rule_engine_baseline")
    OUT_VAL.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
