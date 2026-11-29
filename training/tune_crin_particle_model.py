"""
training/tune_crin_particle_model.py
====================================
Small grid search of the particle-model hyperparameters (likelihood tempering,
location-prior weight, kernel bandwidth) with complaint-grouped 5-fold CV.
The objective is family accuracy + first-listed-component accuracy; it only
picks between a handful of settings, so it cannot overfit individual cases.

Usage: python training/tune_crin_particle_model.py
"""
from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crin_engine import particle as P  # noqa: E402
from training.evaluate_crin_historic import load  # noqa: E402
from training.build_crin_historic_model import cross_validate  # noqa: E402


def main():
    sites, spectra = load()
    rows = []
    for temper, locw, infl in itertools.product([0.25, 0.5, 1.0], [0.0, 0.25, 0.5], [1.0, 1.3, 1.8]):
        P.TEMPER, P.LOCATION_PRIOR_WEIGHT, P.BANDWIDTH_INFLATE = temper, locw, infl
        cv = cross_validate(sites, spectra, 5)
        obj = cv["family_acc"] + cv["comp_first@1"]
        rows.append({"temper": temper, "location_prior_weight": locw, "bandwidth_inflate": infl,
                     "family_acc": cv["family_acc"], "comp_first@1": cv["comp_first@1"],
                     "comp_hit@3": cv["comp_hit@3"], "objective": round(obj, 4)})
        print(json.dumps(rows[-1]), flush=True)
    best = max(rows, key=lambda r: r["objective"])
    print("BEST", json.dumps(best))


if __name__ == "__main__":
    main()
