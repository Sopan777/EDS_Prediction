"""
training/build_cri_historic_model.py
====================================
Fit the CRI particle model (rule_engine/historic_particle.py) on every
labelled, cleaned CRI particle from data/historic/cri_*.{csv,jsonl}
(raw-report hold-out excluded) and write
rule_engine/knowledge/cri_historic_model.json.

``cross_validate()`` uses the complaint-grouped folds of
training/historic_metrics.fold_of (the same folds as the evaluation harness).

Usage:  python training/build_cri_historic_model.py [--folds 5]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rule_engine import historic_particle as HP  # noqa: E402
from training.evaluate_cri_historic import load  # noqa: E402
from training.historic_metrics import fold_of, score_records  # noqa: E402


def fit(sites, spectra, keys):
    keys = list(keys)
    return HP.fit_model([r for k in keys for r in spectra.get(k, [])], [sites[k] for k in keys])


def cross_validate(sites, spectra, k: int = 5):
    recs = []
    for fold in range(k):
        train = [x for x, s in sites.items() if fold_of(s["report_id"], k) != fold]
        test = [x for x, s in sites.items() if fold_of(s["report_id"], k) == fold]
        model = fit(sites, spectra, train)
        for x in test:
            sp = spectra.get(x)
            if not sp:
                continue
            res = HP.predict_cri_particle([r["values"] for r in sp], sites[x].get("location"), model=model)
            recs.append({
                "site_key": x, "report_id": sites[x]["report_id"], "fold": fold,
                "truth_family": sites[x].get("family_code") or "",
                "truth_components": [c for c in (sites[x].get("components") or "").split("|") if c],
                "pred_family": res["family_code"], "pred_components": [c["component_id"] for c in res["components"]],
            })
    out = score_records(recs, f"cri_historic_particle_model_cv{k}")
    out["split"] = "complaint_grouped"
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    a = ap.parse_args(argv)
    sites, spectra = load(include_holdout=False)
    model = fit(sites, spectra, list(sites))
    HP.MODEL_PATH.write_text(json.dumps(model, indent=1), encoding="utf-8")
    HP.load_model.cache_clear()
    cv = cross_validate(sites, spectra, a.folds)
    print(json.dumps({"classes": {k: {kk: v[kk] for kk in ("n_particles", "n_spectra", "source")}
                                  for k, v in model["classes"].items()},
                      "cv": {k: cv[k] for k in ("family_acc", "comp_hit@1", "comp_hit@3", "comp_first@1",
                                                "per_component_recall")}}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
