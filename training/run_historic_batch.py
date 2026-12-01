"""
training/run_historic_batch.py
==============================
Batch-test the historic analyst reports and export the results to Excel
.

    python training/run_historic_batch.py --workspace both --folds 5
    python manage.py run_historic_batch

Every labelled particle is predicted by a model that has not seen its
complaint (complaint-grouped k-fold, ``training.historic_metrics.fold_of``).
Only EDS reports are used: the dataset builders skip other report types and this is re-checked here.
Writes ``outputs/historic_batch_<YYYYmmdd_HHMM>.xlsx`` and a copy named
``outputs/historic_batch_latest.xlsx`` with the sheets Summary, Particles,
Family_Metrics, Component_Metrics, Rule_Validation, Confusion,
Excluded_Flagged.

--ruleset FILE applies a CRIN rule set (sparse overrides JSON) to the CRIN
particle predictions. CRI reports the shipped default engine (historic particle
model with rule-engine fallback, fitted per fold); the full engine comparison
lives in data/historic/cri_validation.json.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from training.historic_metrics import fold_of, score_records  # noqa: E402

OUT = ROOT / "outputs"
HIST = ROOT / "data" / "historic"
SHEETS = ["Summary", "Particles", "Family_Metrics", "Component_Metrics", "Rule_Validation", "Confusion", "Excluded_Flagged"]
from training.cri_row_cleaner import NON_EDS_REPORT as _NON_EDS  # noqa: E402
PARTICLE_COLS = ["workspace", "complaint_id", "fold", "site_key", "source_file", "location", "n_spectra", "analyst_chemistry",
                 "analyst_family", "analyst_components", "predicted_decision", "predicted_family", "predicted_confidence",
                 "predicted_top1", "predicted_top2", "predicted_top3", "family_correct", "hit@1", "hit@3", "first@1", "flag"]


def _truth(site: dict):
    return site.get("family_code") or "", [c for c in (site.get("components") or "").split("|") if c]


def _family_ok(pred: str, truth: str) -> Optional[bool]:
    if not truth:
        return None
    if truth == "EXTERNAL":
        return pred in ("ABSTAIN", "EXTERNAL")
    if truth == "CRIN-F10":
        return pred in ("CRIN-F10", "ABSTAIN")
    return pred == truth


def crin_records(folds: int, params=None) -> List[dict]:
    from crin_engine import particle as P
    from training.build_crin_historic_model import fit
    from training.evaluate_crin_historic import load

    sites, spectra = load()
    recs = []
    for fold in range(folds):
        train = [k for k, s in sites.items() if fold_of(s["report_id"], folds) != fold]
        test = [k for k, s in sites.items() if fold_of(s["report_id"], folds) == fold]
        model = fit(sites, spectra, train)
        for k in test:
            sp = spectra.get(k)
            if not sp:
                continue
            r = P.predict_crin_particle([s["values"] for s in sp], sites[k]["location"], model=model, params=params)
            fam = r["family_code"]
            if r["decision"] in ("insufficient_data", "unknown"):
                fam = "ABSTAIN"
            if r.get("is_external"):
                fam = "EXTERNAL"
            tf, tc = _truth(sites[k])
            recs.append({
                "workspace": "crin", "site": sites[k], "key": k, "fold": fold, "truth_family": tf, "truth_components": tc,
                "pred_family": fam, "pred_components": [c["component_id"] for c in r["components"]],
                "decision": r["decision"], "confidence": r.get("confidence", 0.0),
            })
    return recs


CRI_ENGINE_LABEL = {
    "rule_engine": "rule_engine",
    "historic_model": "historic_model (historic particle model + rule-engine fallback)",
}


def cri_records(folds: int, engine: str = "historic_model") -> List[dict]:
    """CRI particle predictions under complaint-grouped CV.

    ``historic_model`` (the shipped default) fits the CRI particle model on the other folds and
    uses the rule-engine result when the model abstains; ``rule_engine`` needs no training.
    """
    from training.cri_engine_compare import _fit, _historic_pred
    from training.evaluate_cri_historic import load, rule_engine_particle

    sites, spectra = load(include_holdout=False)
    models = {}
    if engine == "historic_model":
        for fold in range(folds):
            models[fold] = _fit(sites, spectra, [k for k, s in sites.items() if fold_of(s["report_id"], folds) != fold])
    recs = []
    for k, s in sites.items():
        sp = spectra.get(k)
        if not sp:
            continue
        fold = fold_of(s["report_id"], folds)
        p = rule_engine_particle(sp, s.get("location", ""))
        fam, comps, decision, conf = p["family"], p["components"], p["decision"], p["compatibility"]
        if engine == "historic_model":
            h_fam, h_comps, res = _historic_pred(models[fold], sp, s)
            if not (h_fam in ("ABSTAIN", "") and p["family"] != "ABSTAIN"):
                fam, comps, decision, conf = h_fam, h_comps, res["decision"], res["confidence"]
        tf, tc = _truth(s)
        recs.append({
            "workspace": "cri", "site": s, "key": k, "fold": fold, "truth_family": tf,
            "truth_components": tc, "pred_family": fam, "pred_components": comps,
            "decision": decision, "confidence": conf,
        })
    return recs


def _particle_row(r: dict, flagged: Dict[str, str]) -> List[Any]:
    s, truth, tcs = r["site"], r["truth_family"], r["truth_components"]
    pc = r["pred_components"]
    ok = _family_ok(r["pred_family"], truth)
    h1 = (pc[0] in tcs) if (tcs and pc) else (False if tcs else None)
    h3 = any(c in tcs for c in pc[:3]) if tcs else None
    f1 = (pc[0] == tcs[0]) if (tcs and pc) else (False if tcs else None)
    flag = flagged.get(r["key"], "")
    if re.search(r"CRI\s*\.\s*I", s.get("file", "")) and r["workspace"] == "crin" and not re.search(r"CRIN", s.get("file", ""), re.I):
        flag = (flag + "; " if flag else "") + "CRI report filed in the CRIN corpus"
    return [r["workspace"], s["report_id"], r["fold"], r["key"], s.get("file", ""), s.get("location", ""), int(s.get("n_spectra") or 0),
            s.get("chemistry_raw", ""), truth, "|".join(tcs), r["decision"], r["pred_family"], round(float(r["confidence"] or 0), 4),
            *(pc[i] if len(pc) > i else "" for i in range(3)), ok, h1, h3, f1, flag]


def build_workbook(workspaces: List[str], folds: int, out_dir: Path, params=None) -> Dict[str, Any]:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    all_recs: Dict[str, List[dict]] = {}
    if "crin" in workspaces:
        all_recs["crin"] = crin_records(folds, params)
    if "cri" in workspaces:
        all_recs["cri"] = cri_records(folds)
    for ws_name, recs in all_recs.items():  # only EDS reports
        bad = [r for r in recs if _NON_EDS.search(r["site"].get("file", ""))]
        if bad:
            raise RuntimeError(f"non-EDS report(s) reached the batch input: {[r['site']['file'] for r in bad][:3]}")

    rv = {}
    for ws_name in workspaces:
        p = HIST / f"rule_validation_{ws_name}.json"
        rv[ws_name] = json.loads(p.read_text(encoding="utf-8")) if p.exists() else None
    flagged = {ws_name: {f["row_ref"]: f"label/chemistry mismatch ({f['analyst_component']} vs {f['measured_family']})"
                         for f in (rv[ws_name] or {}).get("flagged_rows", [])} for ws_name in workspaces}

    wb = Workbook()
    wb.remove(wb.active)
    sheets = {name: wb.create_sheet(name) for name in SHEETS}

    def write(ws, header, rows):
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, h in enumerate(header, 1):
            width = max([len(str(h))] + [len(str(x.value)) for x in ws[get_column_letter(i)][1:60] if x.value is not None])
            ws.column_dimensions[get_column_letter(i)].width = min(60, width + 2)

    summary_rows, fam_rows, comp_rows, conf_rows, p_rows, ex_rows = [], [], [], [], [], []
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    baseline = {"crin": {"family_acc": 0.896, "comp_hit@1": 0.8696, "comp_hit@3": 0.9231, "comp_first@1": 0.8395}}
    cri_val = HIST / "cri_validation.json"
    cri_val = json.loads(cri_val.read_text(encoding="utf-8")) if cri_val.exists() else {}
    if cri_val:
        b = cri_val.get("baseline", {})
        baseline["cri"] = {k: b.get(k) for k in ("family_acc", "comp_hit@1", "comp_hit@3", "comp_first@1")}
    for ws_name, recs in all_recs.items():
        for r in recs:
            p_rows.append(_particle_row(r, flagged[ws_name]))
        keep = [r for r in recs if r["key"] not in flagged[ws_name]]
        res = score_records([{**r, "pred_family": r["pred_family"]} for r in keep], ws_name)
        n_ft = sum(1 for r in recs if r["truth_family"])
        status = "complete"
        missing = ""
        if ws_name == "cri":
            status = cri_val.get("status", "partial")
            missing = f"{len((cri_val.get('missing_inputs') or {}).get('raw_reports', []))} complaints without raw CRI report"
        summary_rows.append([
            ws_name, now, "combined (historic particle model + rule-engine fallback)" if ws_name == "crin" else CRI_ENGINE_LABEL["historic_model"],
            "version 0 (shipped defaults)" if params is None else "custom rule set", folds, len(recs), n_ft,
            res["particles_component_labelled"], res["family_acc"], res["family_abstain_rate"], res["comp_hit@1"],
            res["comp_hit@3"], res["comp_first@1"],
            (baseline.get(ws_name) or {}).get("family_acc"), (baseline.get(ws_name) or {}).get("comp_hit@3"),
            round(res["comp_hit@3"] - (baseline.get(ws_name) or {}).get("comp_hit@3", 0) , 4) if (baseline.get(ws_name) or {}).get("comp_hit@3") is not None else None,
            status, missing, len(flagged[ws_name]),
        ])
        # family metrics
        by_truth = defaultdict(lambda: [0, 0, 0])  # n, correct, abstained
        pred_n = Counter()
        pred_tp = Counter()
        for r in keep:
            if r["truth_family"]:
                t = by_truth[r["truth_family"]]
                t[0] += 1
                ok = _family_ok(r["pred_family"], r["truth_family"])
                t[1] += bool(ok)
                t[2] += r["pred_family"] == "ABSTAIN"
                conf_rows.append((ws_name, r["truth_family"], r["pred_family"]))
            pred_n[r["pred_family"]] += 1
            if r["truth_family"] and r["pred_family"] == r["truth_family"]:
                pred_tp[r["pred_family"]] += 1
        for fam in sorted(set(by_truth) | set(pred_n)):
            n, c, ab = by_truth.get(fam, [0, 0, 0])
            fam_rows.append([ws_name, fam, n, c, round(c / n, 4) if n else None,
                             round(pred_tp[fam] / pred_n[fam], 4) if pred_n.get(fam) else None,
                             round(c / n, 4) if n else None, ab])
        for comp, v in res["per_component_recall"].items():
            if isinstance(v, str):
                comp_rows.append([ws_name, comp, int(re.search(r"n=(\d+)", v).group(1)), None, None, None, "insufficient data"])
            else:
                comp_rows.append([ws_name, comp, v["n"], v["hit@1"], v["hit@3"], v["hit@1"], "ok"])
        # excluded / flagged
        log_path = HIST / ("build_log.json" if ws_name == "crin" else "cri_build_log.json")
        if log_path.exists():
            log = json.loads(log_path.read_text(encoding="utf-8"))
            for f in log.get("non_eds_skipped", []):
                ex_rows.append([ws_name, f, f, "excluded:non_eds_report", "not an EDS report (never evaluated)", ""])
            for key in ("no_spectra", "errors"):
                for item in log.get(key, []):
                    ex_rows.append([ws_name, item if isinstance(item, str) else item[0], item if isinstance(item, str) else item[0],
                                    f"excluded:{key}", "no usable EDS spectrum table" if key == "no_spectra" else str(item[1:]), ""])
            for d in log.get("duplicates", []):
                ex_rows.append([ws_name, d[0], str(d[1:]), "excluded:duplicate", "same spectra as an earlier report/particle", ""])
            for e in log.get("excluded", []):
                ex_rows.append([ws_name, e.get("source", ""), e.get("row_ref", ""), e.get("outcome", ""), e.get("reason", ""), ""])
        for f in (rv[ws_name] or {}).get("flagged_rows", []):
            ex_rows.append([ws_name, f.get("report_id", ""), f["row_ref"], "flag:label_chemistry_mismatch",
                            f"analyst component {f['analyst_component']} (documented {f['expected_family']}) vs measured {f['measured_family']}",
                            f"p={f['probability']}"])
        for r in recs:
            if r["site"].get("file") and re.search(r"CRI\s*\.\s*I", r["site"]["file"]) and ws_name == "crin" and not re.search(r"CRIN", r["site"]["file"], re.I):
                ex_rows.append([ws_name, r["site"]["file"], r["key"], "flag:cri_report_in_crin_corpus", "CRI complaint filed under a CRIN.I.* id in the CRIN corpus", ""])
    # rule validation sheet
    rule_rows = []
    for ws_name in workspaces:
        rep = rv[ws_name]
        if not rep:
            continue
        for f in rep["families"]:
            rule_rows.append([ws_name, "family", f["family"], "", f["support"], f["precision"], f["recall"], f["hit_rate"], f["action"],
                              json.dumps(f["evidence"], ensure_ascii=False)])
        for c in rep["components"]:
            rule_rows.append([ws_name, "component", c["family"], c["component"], c["support"], None, None, None, c["action"],
                              json.dumps(c["evidence"], ensure_ascii=False)])
    conf = Counter(conf_rows)
    conf_long = [[w, t, p, n] for (w, t, p), n in sorted(conf.items())]

    write(sheets["Summary"], ["workspace", "run_time", "engine", "rule_set", "folds", "particles", "family_labelled", "component_labelled",
                              "family_acc", "abstain_rate", "comp_hit@1", "comp_hit@3", "comp_first@1", "baseline_family_acc",
                              "baseline_comp_hit@3", "delta_comp_hit@3", "data_status", "missing_inputs", "flagged_particles"], summary_rows)
    write(sheets["Particles"], PARTICLE_COLS, p_rows)
    write(sheets["Family_Metrics"], ["workspace", "family", "support", "correct", "accuracy", "precision", "recall", "abstained"], fam_rows)
    write(sheets["Component_Metrics"], ["workspace", "component", "n_first_listed", "hit@1", "hit@3", "recall", "status"], comp_rows)
    write(sheets["Rule_Validation"], ["workspace", "rule_type", "family", "component", "support", "precision", "recall", "hit_rate",
                                      "action", "evidence"], rule_rows)
    write(sheets["Confusion"], ["workspace", "truth_family", "predicted_family", "count"], conf_long)
    write(sheets["Excluded_Flagged"], ["workspace", "source", "row_ref", "outcome", "reason", "details"], ex_rows)
    # matrix block per workspace (below the long form)
    ws = sheets["Confusion"]
    for w in workspaces:
        fams = sorted({t for (ww, t, _), _n in conf.items() if ww == w})
        preds = sorted({p for (ww, _, p), _n in conf.items() if ww == w})
        ws.append([])
        ws.append([f"{w} confusion matrix (rows = analyst family, columns = predicted)"] + preds)
        for t in fams:
            ws.append([t] + [conf.get((w, t, p), 0) for p in preds])

    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M")
    path = out_dir / f"historic_batch_{stamp}.xlsx"
    wb.save(path)
    latest = out_dir / "historic_batch_latest.xlsx"
    shutil.copy2(path, latest)
    return {"path": str(path), "latest": str(latest), "summary": summary_rows, "particles": len(p_rows)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default="both", choices=["cri", "crin", "both"])
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--ruleset", help="CRIN rule set overrides JSON")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    params = None
    if a.ruleset:
        import os
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
        from services.rules.ruleset import crin_particle_params, effective_from_overrides
        params = crin_particle_params(effective_from_overrides("crin", json.loads(Path(a.ruleset).read_text(encoding="utf-8"))))
    res = build_workbook(["cri", "crin"] if a.workspace == "both" else [a.workspace], a.folds, Path(a.out), params)
    print(json.dumps({k: v for k, v in res.items() if k != "summary"}, indent=1))
    for row in res["summary"]:
        print(row)
    return 0


if __name__ == "__main__":
    sys.exit(main())
