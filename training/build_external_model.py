"""
training/build_external_model.py
================================
Build and validate the probable-external-source models (rule_engine/external_model.py) from
the historic "Probable external source" labels of the CRI and CRIN analyst reports.

Validation: complaint-grouped 5-fold cross-validation (md5(report_id) % 5). In each fold the
particle model and the external model are fitted on the training complaints only; the
material class used for the external ranking is the *predicted* class of the particle, as in
real use. Metrics over particles with at least one external-source label:

  hit@1 / hit@3   a top-1 / top-3 predicted source is one of the analyst's sources
  first@1         top-1 equals the analyst's first-listed source
  per source      recall (hit@3) for each first-listed source, e.g. HPP

Baseline: the workspace-wide most frequent sources (no class, location or composition).

Outputs: rule_engine/knowledge/cri_external_model.json, crin_engine/knowledge/crin_external_model.json,
         data/historic/external_validation.json
Usage:   python training/build_external_model.py [--folds 5] [--weights]
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from rule_engine import external_model as X  # noqa: E402
from rule_engine.external_sources import NO_EXTERNAL_SOURCE, parse_external_sources  # noqa: E402
from training.historic_metrics import fold_of  # noqa: E402

OUT_VAL = ROOT / "data" / "historic" / "external_validation.json"
MIN_SUPPORT = 5


def _load(ws):
    """(sites, raw spectrum rows per site, spectrum values per site) via the training loaders."""
    if ws == "crin":
        from training.evaluate_crin_historic import load
        sites, rows = load()
    else:
        from training.evaluate_cri_historic import load
        sites, rows = load(include_holdout=False)
    values = {k: [r["values"] for r in v] for k, v in rows.items()}
    return sites, rows, values


def _truth_class(ws, s):
    return (s.get("chemistry_class") if ws == "crin" else s.get("family_code")) or "UNLABELLED"


def _rows(ws, sites, keys):
    return [{"site_key": k, "cls": _truth_class(ws, sites[k]), "location": sites[k].get("location") or "OTHER",
             "external_source_raw": sites[k].get("external_source_raw", "")} for k in keys]


class Workspace:
    """Particle model fit + class prediction per workspace (CRIN particle.py, CRI historic_particle.py)."""

    def __init__(self, ws, sites, rows, spectra):
        self.ws, self.sites, self.rows, self.spectra = ws, sites, rows, spectra

    def fit_particle(self, keys):
        if self.ws == "crin":
            from training.build_crin_historic_model import fit
            return fit(self.sites, self.rows, keys)
        from training.cri_engine_compare import _fit
        return _fit(self.sites, self.rows, keys)

    def predict_class(self, model, key):
        sp = self.spectra.get(key, [])
        loc = self.sites[key].get("location") or "OTHER"
        if self.ws == "crin":
            from crin_engine import particle as P
            r = P.predict_crin_particle(sp, loc, model=model)
            return r.get("class") if r.get("decision") != "insufficient_data" else None
        from rule_engine import historic_particle as HP
        r = HP.predict_cri_particle(sp, loc, model=model)
        if r.get("is_external"):
            return "EXTERNAL"
        return r.get("class") or None


def evaluate(ws, folds=5):
    sites, rows, spectra = _load(ws)
    W = Workspace(ws, sites, rows, spectra)
    recs = []
    for fold in range(folds):
        train = [k for k, s in sites.items() if fold_of(s["report_id"], folds) != fold]
        test = [k for k, s in sites.items() if fold_of(s["report_id"], folds) == fold]
        pmodel = W.fit_particle(train)
        xmodel = X.fit(_rows(ws, sites, train), spectra, pmodel.get("bandwidth"))
        for k in test:
            truth = parse_external_sources(sites[k].get("external_source_raw", ""))["sources"]
            if not truth or not spectra.get(k):
                continue
            cls = W.predict_class(pmodel, k)
            pred = X.predict(ws, spectra[k], cls, sites[k].get("location") or "OTHER", model=xmodel)
            base = [s for s, _ in Counter(xmodel["global_prior"]).most_common() if s != NO_EXTERNAL_SOURCE]
            recs.append({"key": k, "truth": truth, "pred": [s["id"] for s in pred["sources"]], "base": base[:X.TOP_K],
                         "cls": cls, "truth_cls": _truth_class(ws, sites[k])})
    return recs


def score(recs, field):
    n = len(recs)
    if not n:
        return {"n": 0}
    h1 = sum(bool(r[field]) and r[field][0] in r["truth"] for r in recs)
    h3 = sum(any(s in r["truth"] for s in r[field][:3]) for r in recs)
    f1 = sum(bool(r[field]) and r[field][0] == r["truth"][0] for r in recs)
    per = defaultdict(lambda: [0, 0])
    for r in recs:
        per[r["truth"][0]][0] += 1
        per[r["truth"][0]][1] += any(s in r["truth"] for s in r[field][:3])
    return {"n": n, "hit@1": round(h1 / n, 4), "hit@3": round(h3 / n, 4), "first@1": round(f1 / n, 4),
            "per_first_source_hit@3": {s: (round(h / c, 3) if c >= MIN_SUPPORT else f"insufficient data (n={c})")
                                       for s, (c, h) in sorted(per.items(), key=lambda kv: -kv[1][0])},
            "per_first_source_n": {s: c for s, (c, _) in sorted(per.items(), key=lambda kv: -kv[1][0])}}


def hpp_presence(recs, field):
    """Particles whose analyst listed an HPP-group source, and how often one is in the top 3."""
    grp = {"HPP", "HPP_SLEEVE", "HPP_UNION_NUT"}
    sel = [r for r in recs if grp & set(r["truth"])]
    hit = sum(bool(grp & set(r[field][:3])) for r in sel)
    return {"n": len(sel), "hpp_group_in_top3": round(hit / len(sel), 4) if sel else None}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--weights", action="store_true", help="also try composition / global weights")
    a = ap.parse_args(argv)
    report = {"split": "complaint_grouped", "folds": a.folds}
    for ws in ("cri", "crin"):
        if a.weights:
            for cw in (0.0, 0.5, 1.0, 2.0):
                for gw in (0.1, 0.25, 0.5):
                    X.COMPOSITION_WEIGHT, X.GLOBAL_WEIGHT = cw, gw
                    s = score(evaluate(ws, a.folds), "pred")
                    print(ws, "composition", cw, "global", gw, {k: s[k] for k in ("hit@1", "hit@3", "first@1")}, flush=True)
            X.COMPOSITION_WEIGHT, X.GLOBAL_WEIGHT = 1.0, 0.25
        recs = evaluate(ws, a.folds)
        report[ws] = {"model": score(recs, "pred"), "baseline_most_frequent": score(recs, "base"),
                      "hpp_model": hpp_presence(recs, "pred"), "hpp_baseline": hpp_presence(recs, "base"),
                      "settings": {"composition_weight": X.COMPOSITION_WEIGHT, "global_weight": X.GLOBAL_WEIGHT}}
        sites, rows, spectra = _load(ws)
        pmodel = Workspace(ws, sites, rows, spectra).fit_particle(list(sites))
        full = X.fit(_rows(ws, sites, list(sites)), spectra, pmodel.get("bandwidth"))
        X.MODEL_PATHS[ws].write_text(json.dumps(full, indent=1, sort_keys=True), encoding="utf-8")
        print(ws, json.dumps({k: report[ws][k] for k in ("hpp_model", "hpp_baseline")}),
              {k: report[ws]["model"][k] for k in ("n", "hit@1", "hit@3", "first@1")},
              "baseline", {k: report[ws]["baseline_most_frequent"][k] for k in ("hit@1", "hit@3", "first@1")}, flush=True)
    X.load.cache_clear()
    OUT_VAL.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
