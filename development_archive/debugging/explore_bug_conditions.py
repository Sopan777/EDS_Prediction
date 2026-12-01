"""
training/explore_bug_conditions.py
==================================
Diagnostics for the exploratory bug-condition checks (design.md "Exploratory
Bug Condition Checking", items 1-3, plus counterexamples for UI-4 and 1.13).
Runs on the unfixed engines; writes data/historic/exploration_diagnostics.json.
The findings are written up in docs/exploration_findings.md.

Usage:  python training/explore_bug_conditions.py
"""
from __future__ import annotations

import csv
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from training.cri_row_cleaner import ELEMENT_ORDER, SHIFT_ORDER, shift_test  # noqa: E402
from training.historic_metrics import fold_of, per_component_recall  # noqa: E402

PRIMARY = ROOT / "data" / "primary"
WEAK = ("CRI_INJECTOR_BODY", "ARMATURE_PLATE", "ARMATURE_GUIDE", "VFK_SHIM")


def shift_counts():
    import pandas as pd

    out = {}
    for name, wide in (("EDS_Internal_Report_Particle_Dataset.csv", True), ("eds_spectra_clean.csv", False)):
        df = pd.read_csv(PRIMARY / name)
        rows = []
        for _, r in df.iterrows():
            ks = range(1, 6) if wide else [None]
            for k in ks:
                vals = {}
                for el in ELEMENT_ORDER:
                    v = r.get(f"Spectrum_{k}_{el}" if wide else el)
                    if v == v and v is not None:
                        vals[el] = float(v)
                if vals:
                    rows.append(vals)
        with_in = [v for v in rows if "In" in v]
        export_order_ok = [v for v in with_in if shift_test(v, ELEMENT_ORDER)[0]]
        atomic_ok = [v for v in with_in if shift_test(v, SHIFT_ORDER)[0]]
        out[name] = {
            "spectra": len(rows),
            "in_non_empty": len(with_in),
            "pass_shift_test_export_column_order": len(export_order_ok),
            "pass_shift_test_atomic_number_order": len(atomic_ok),
            "ambiguous_after_atomic_order": len(with_in) - len(atomic_ok),
            "mn_over_50_before_repair": sum(1 for v in with_in if v.get("Mn", 0) > 50),
        }
    return out


def cri_grouped_baseline(k=5):
    from training.evaluate_cri_historic import load, rule_engine_particle

    sites, spectra = load(include_holdout=False)
    recs = []
    for key, s in sites.items():
        sp = spectra.get(key)
        comps = [c for c in s["components"].split("|") if c]
        if not sp:
            continue
        p = rule_engine_particle(sp, s["location"])
        recs.append({"key": key, "fold": fold_of(s["report_id"], k), "truth_family": s["family_code"],
                     "truth_components": comps, "pred_family": p["family"], "pred_components": p["components"],
                     "compat": p["component_compat"], "family_ids": p["family_ids"]})
    labelled = [r for r in recs if r["truth_components"]]
    n = len(labelled)
    hit1 = sum(r["pred_components"][:1] == r["truth_components"][:1] or (r["pred_components"][:1] and r["pred_components"][0] in r["truth_components"]) for r in labelled)
    hit3 = sum(any(c in r["truth_components"] for c in r["pred_components"][:3]) for r in labelled)
    per_comp = per_component_recall(labelled)
    weak = {c: per_comp.get(c, "insufficient data (n=0)") for c in WEAK}
    fam_n = sum(1 for r in recs if r["truth_family"])
    fam_ok = sum(1 for r in recs if r["truth_family"] and (r["pred_family"] == r["truth_family"] or (r["truth_family"] == "EXTERNAL" and r["pred_family"] == "ABSTAIN")))
    # same-steel tie test: F1a / F2 particles where the analyst's first component is ranked but not first
    gaps, misses_ranked, misses_unranked = [], 0, 0
    for r in labelled:
        if r["pred_family"] not in ("F1a", "F2"):
            continue
        first = r["truth_components"][0]
        if r["pred_components"][:1] == [first]:
            continue
        if first in r["compat"] and r["pred_components"]:
            misses_ranked += 1
            gaps.append(round(r["compat"][r["pred_components"][0]] - r["compat"][first], 4))
        else:
            misses_unranked += 1
    small = sum(1 for g in gaps if g < 0.05)
    return {
        "particles_with_spectra": len(recs),
        "particles_component_labelled": n,
        "comp_hit@1": round(hit1 / max(1, n), 4),
        "comp_hit@3": round(hit3 / max(1, n), 4),
        "family_labelled": fam_n,
        "family_acc": round(fam_ok / max(1, fam_n), 4),
        "per_component_recall": per_comp,
        "weak_components": weak,
        "first_component_counts": Counter(r["truth_components"][0] for r in labelled).most_common(),
        "tie_test": {
            "f1a_f2_misses_with_analyst_component_ranked": misses_ranked,
            "f1a_f2_misses_analyst_component_not_ranked": misses_unranked,
            "gaps": sorted(gaps),
            "share_gap_below_0.05": round(small / max(1, len(gaps)), 4),
        },
    }


def ui4_counterexample():
    import django
    django.setup()
    from apps.crin.models import CRINAnalysisHistory
    from apps.crin.views import _reconstruct_full_result_from_crin_history

    rec = CRINAnalysisHistory(id="crin-legacy-x", timestamp="2024-01-01 10:00:00", decision="IDENTIFIED",
                              composition_json=json.dumps({"Fe": 96.5, "Cr": 1.1, "Mn": 1.2}), full_result_json=None,
                              particle_location="Z Hole")
    try:
        _reconstruct_full_result_from_crin_history(rec)
        return {"raised": None}
    except Exception as e:  # the history view swallows this with `except Exception: pass`
        return {"raised": type(e).__name__, "message": str(e)[:200]}


def hss_valve_piece_rows():
    path = PRIMARY / "CRIN_Spectra_Consolidation.csv"
    non_metal = {"C", "O", "N", "F", "Cl", "Br", "Na", "K", "Ca", "Mg", "Rb"}
    out, vp = [], 0
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("ComponentName") or "").strip().lower() != "valve piece":
                continue
            vp += 1
            vals = {}
            for k, v in row.items():
                if k and len(k) <= 2 and k[0].isupper() and k not in non_metal:
                    try:
                        vals[k] = float(v)
                    except (TypeError, ValueError):
                        pass
            tot = sum(v for v in vals.values() if v > 0)
            if tot and 100 * vals.get("W", 0) / tot >= 3 and 100 * vals.get("Mo", 0) / tot >= 3:
                out.append({"row_ref": f"CRIN_Spectra_Consolidation.csv:{row['Sr No']}",
                            "W": round(100 * vals.get("W", 0) / tot, 2), "Mo": round(100 * vals.get("Mo", 0) / tot, 2),
                            "V": round(100 * vals.get("V", 0) / tot, 2), "Cr": round(100 * vals.get("Cr", 0) / tot, 2),
                            "report": row.get("Complaint No.")})
    return {"valve_piece_rows": vp, "hss_level_rows": len(out), "rows": out}


def main():
    res = {
        "shift_detection": shift_counts(),
        "cri_grouped_baseline_rule_engine": cri_grouped_baseline(),
        "ui4_legacy_history_reconstruction": ui4_counterexample(),
        "hss_valve_piece": hss_valve_piece_rows(),
    }
    out = ROOT / "data" / "historic" / "exploration_diagnostics.json"
    out.write_text(json.dumps(res, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(res, indent=1, ensure_ascii=False)[:8000])


if __name__ == "__main__":
    main()
