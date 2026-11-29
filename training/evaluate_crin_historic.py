"""
training/evaluate_crin_historic.py
==================================
Evaluate the CRIN engine against the analysts' historic labels
(data/historic/crin_spectra.jsonl + crin_sites.csv, built by
training/build_crin_historic_dataset.py).

Metrics are per particle (all spectra of a particle pooled), because the
analyst labels a particle, not a single spectrum:

  family_acc      predicted material family == family implied by the
                  analyst's 'Chemistry' cell (EXTERNAL = non-injector
                  material such as cast iron, refractory, Al alloy;
                  counted correct when the engine abstains or says
                  non-injector)
  comp_hit@1/@3   top-1 / any of top-3 predicted components appears in
                  the analyst's 'Probable injector source' list
  comp_first@1    top-1 equals the first (most likely) listed source

Usage:  python training/evaluate_crin_historic.py [--engine current|historic]
                [--json out.json]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

DATA = ROOT / "data" / "historic"

# score() / family_correct() live in training/historic_metrics.py (shared with
# the CRI harness); re-exported here so existing CRIN imports keep working.
from training.historic_metrics import NON_INJECTOR_FAMILIES, family_correct, score  # noqa: E402,F401


def load():
    sites = {r["site_key"]: r for r in csv.DictReader(open(DATA / "crin_sites.csv", encoding="utf-8"))}
    spectra = defaultdict(list)
    for line in open(DATA / "crin_spectra.jsonl", encoding="utf-8"):
        r = json.loads(line)
        spectra[r["site_key"]].append(r)
    return sites, spectra


def predict_particle_current(spectra, location):
    """Baseline: original engine, per spectrum, then compat-weighted family vote."""
    from crin_engine.scoring import predict_crin_spectrum
    fam_votes = Counter()
    comp_scores = Counter()
    for s in spectra:
        p = predict_crin_spectrum(s["values"], location_hint=location)
        fam = p.get("familyCode", "UNKNOWN")
        if p.get("decision") in ("INSUFFICIENT_DATA", "UNKNOWN"):
            fam = "ABSTAIN"
        fam_votes[fam] += max(0.05, p.get("family_compatibility", 0.0) or 0.05)
        for c in p.get("candidates", [])[:6]:
            comp_scores[c["component_id"]] += c.get("compatibility", 0.0)
    fam = fam_votes.most_common(1)[0][0] if fam_votes else "ABSTAIN"
    comps = [c for c, _ in comp_scores.most_common(6)]
    return fam, comps


def predict_particle_historic(spectra, location):
    from crin_engine.particle import predict_crin_particle
    res = predict_crin_particle([s["values"] for s in spectra], location_hint=location)
    fam = res["family_code"]
    if res["decision"] in ("insufficient_data", "unknown"):
        fam = "ABSTAIN"
    if res.get("is_external"):
        fam = "EXTERNAL"
    return fam, [c["component_id"] for c in res["components"]]


def evaluate(engine: str, report_filter=None):
    sites, spectra = load()
    fn = predict_particle_current if engine == "current" else predict_particle_historic
    return score(fn, sites, spectra, engine, report_filter)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--engine", default="current", choices=["current", "historic"])
    ap.add_argument("--json")
    a = ap.parse_args()
    res = evaluate(a.engine)
    txt = json.dumps(res, indent=1)
    print(txt)
    if a.json:
        Path(a.json).write_text(txt, encoding="utf-8")


if __name__ == "__main__":
    main()
