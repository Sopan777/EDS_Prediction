"""
training/build_cri_historic_dataset.py
======================================
Build the labelled CRI historic dataset.

Inputs, checked in this order (each outcome is recorded in the build log):

1. Raw CRI reports
   * data/cri_reports_raw/CRI/ (.doc, .docx and .pdf)
   * data/cri_reports_docx/**/*.docx
   * data/reports/*CRI.I*.docx|pdf           (scored as a raw-report HOLD-OUT set)
   * CRI reports filed in the CRIN corpus (data/crin_reports_docx, read in place)
   * any --raw <dir>
2. Tabular fallback
   * data/primary/EDS_Internal_Report_Particle_Dataset.csv|xlsx  (wide, 5 spectra/site)
   * data/primary/eds_spectra_clean.csv                         (long, 1 spectrum/row)
   * any --table <file>

A raw report always wins over tabular rows of the same complaint. Every row
goes through training/cri_row_cleaner.py; only EDS reports are used.

Outputs: data/historic/cri_sites.csv, cri_spectra.jsonl, cri_build_log.json.
When raw reports are missing for complaints that only exist as tabular rows,
the build log says ``"status": "partial"`` and lists them. No label is invented.

Usage:  python training/build_cri_historic_dataset.py [--raw DIR ...] [--table FILE ...]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import warnings
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any, Dict, List, Optional

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from training.cri_row_cleaner import (  # noqa: E402
    ELEMENT_ORDER, clean_row, is_non_eds_report,
)
from rule_engine.historic_labels import (  # noqa: E402
    cri_complaint_id, normalize_cri_chemistry, normalize_cri_location, parse_cri_component_sources,
)

OUT = ROOT / "data" / "historic"
PRIMARY = ROOT / "data" / "primary"
HOLDOUT_DIR = ROOT / "data" / "reports"

SITE_FIELDS = [
    "site_key", "report_id", "file", "source_kind", "holdout", "stage", "customer", "injector_no",
    "location_raw", "location", "particle_index", "n_spectra", "chemistry_raw", "family_code",
    "surface_coating", "injector_source_raw", "components", "components_uncertain",
    "components_unresolved", "clean_outcome", "clean_reasons", "external_source_raw",
]


def _stage(name: str) -> str:
    n = name.lower()
    if "field" in n:
        return "Field"
    if "0km" in n.replace(" ", "") or "0 km" in n:
        return "0 Km"
    return ""


def _label_fields(chem_raw: str, inj_raw: str) -> Dict[str, Any]:
    comps = parse_cri_component_sources(inj_raw)
    return {
        "chemistry_raw": chem_raw or "",
        "family_code": normalize_cri_chemistry(chem_raw),
        "injector_source_raw": inj_raw or "",
        "components": "|".join(comps["components"]),
        "components_uncertain": "|".join(comps["uncertain"]),
        "components_unresolved": "|".join(comps["unresolved"]),
    }


# ---------------------------------------------------------------------------
# raw reports
# ---------------------------------------------------------------------------
def discover_raw(extra: List[Path]) -> List[Dict[str, Any]]:
    found: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()

    def add(p: Path, holdout: bool, origin: str):
        key = str(p.resolve()).lower()
        if key not in found:
            found[key] = {"path": p, "holdout": holdout, "origin": origin}

    for base in (ROOT / "data" / "cri_reports_raw", ROOT / "data" / "cri_reports_docx"):
        if base.exists():
            for p in sorted(base.rglob("*")):
                if p.suffix.lower() in (".doc", ".docx", ".pdf"):
                    add(p, False, str(base.relative_to(ROOT)))
    if HOLDOUT_DIR.exists():
        for p in sorted(HOLDOUT_DIR.glob("*")):
            if re.search(r"CRI\s*\.\s*I", p.name) and p.suffix.lower() in (".doc", ".docx", ".pdf"):
                add(p, True, "data/reports (hold-out)")
    for base in (ROOT / "data" / "crin_reports_raw", ROOT / "data" / "crin_reports_docx"):
        for p in sorted(base.rglob("*")):
            if (p.suffix.lower() in {".doc", ".docx"}
                    and re.search(r"CRI\s*[\.\s]\s*I", p.name) and not re.search(r"CRIN", p.name, re.I)):
                add(p, False, f"{base.relative_to(ROOT)} (CRI report filed in the CRIN corpus)")
    for d in extra:
        for p in sorted(Path(d).rglob("*")):
            if p.suffix.lower() in (".doc", ".docx", ".pdf"):
                add(p, False, f"--raw {d}")
    return list(found.values())


def load_raw(entry: Dict[str, Any], log: Dict[str, Any], seen: set) -> List[Dict[str, Any]]:
    from services.eds.cri_report_parser import parse_cri_report

    path: Path = entry["path"]
    rel = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
    try:
        rep = parse_cri_report(path)
    except Exception as e:
        log["raw_errors"].append([rel, str(e)[:160]])
        return []
    meta = rep["meta"]
    header = meta.get("header", "")
    if is_non_eds_report(path.name, header[:400]):
        log["excluded"].append({"source": rel, "row_ref": rel, "outcome": "excluded:non_eds_report", "reason": "not an EDS report"})
        return []
    cno = meta.get("complaint_no") or ""
    if re.search(r"CRIN", cno, re.I) or re.search(r"CC-CRIN", meta.get("report_no") or "", re.I):
        log["excluded"].append({
            "source": rel, "row_ref": rel, "outcome": "excluded:not_cri",
            "reason": f"file name says CRI but the report is a CRIN report (complaint '{cno}', report '{meta.get('report_no')}')",
        })
        return []
    rid = cri_complaint_id(path.name, cno)
    loc_raw = meta.get("location") or ""
    rows = []
    for p in rep["particles"]:
        lab = p.get("labels") or {}
        raw_row = {
            "source_file": rel, "header": header[:400],
            "location": loc_raw,
            "chemistry": lab.get("chemistry", ""),
            "surface_coating": lab.get("surface_coating", ""),
            "probable_injector_source": lab.get("injector_source", ""),
            "external_source_raw": lab.get("external_source", ""),
        }
        clean, outcome, reasons = clean_row(raw_row, [s["values"] for s in p["spectra"]], seen, ELEMENT_ORDER)
        if clean is None:
            log["excluded"].append({"source": rel, "row_ref": f"{rel}#site{p['index']}", "outcome": outcome, "reason": "; ".join(reasons)})
            continue
        if not clean["spectra"] and not lab:
            continue
        rows.append(_site_row(
            rid, rel, rep["source_kind"], entry["holdout"], _stage(path.name), meta.get("customer", ""),
            meta.get("injector_no", ""), clean.get("location") or loc_raw, p["index"], clean, outcome, reasons,
        ))
    return rows


def _site_row(rid, rel, kind, holdout, stage, customer, injector_no, loc_raw, idx, clean, outcome, reasons):
    row = {
        "site_key": f"{rid}|{Path(rel).stem[:60]}|{idx}",
        "report_id": rid, "file": rel, "source_kind": kind, "holdout": int(bool(holdout)),
        "stage": stage, "customer": customer or "", "injector_no": injector_no or "",
        "location_raw": loc_raw or "",
        "location": normalize_cri_location(loc_raw or rel),
        "particle_index": idx, "n_spectra": len(clean["spectra"]),
        "surface_coating": clean.get("surface_coating", ""),
        "clean_outcome": outcome, "clean_reasons": "; ".join(reasons),
        "external_source_raw": re.sub(r"\s+", " ", clean.get("external_source_raw") or "").strip(),
    }
    row.update(_label_fields(clean.get("chemistry", ""), clean.get("probable_injector_source", "")))
    row["_spectra"] = clean["spectra"]
    row["_spectrum_outcomes"] = clean["spectrum_outcomes"]
    return row


# ---------------------------------------------------------------------------
# tabular rows
# ---------------------------------------------------------------------------
def _read_table(path: Path):
    import pandas as pd

    if path.suffix.lower() in (".xlsx", ".xls"):
        return pd.read_excel(path)
    return pd.read_csv(path)


def _num_or_none(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def load_tables(paths: List[Path], log: Dict[str, Any]) -> "OrderedDict[str, Dict[str, Any]]":
    """Merge wide and long tables into sites keyed by (source_file, site_index)."""
    sites: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
    for path in paths:
        df = _read_table(path)
        rel = str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path)
        log["inputs"]["tables"].append({"path": rel, "rows": int(len(df)), "columns": int(len(df.columns))})
        wide = any(str(c).startswith("Spectrum_1_") for c in df.columns)
        for i, r in df.iterrows():
            src = str(r.get("source_file", "") or "")
            key = f"{src}|{r.get('site_index', '')}"
            site = sites.setdefault(key, {"source_file": src, "site_index": r.get("site_index", ""), "fields": {}, "spectra": [], "refs": []})
            site["refs"].append(f"{path.name}:{i + 2}")
            for fld in ("location", "chemistry", "surface_coating", "probable_injector_source",
                        "Probable_Internal_Source", "report_no", "complaint_no", "customer", "injector_no"):
                v = r.get(fld)
                if v is not None and str(v) != "nan" and str(v).strip() and not site["fields"].get(fld):
                    site["fields"][fld] = str(v)
            if wide:
                for k in range(1, 6):
                    vals = {}
                    for el in ELEMENT_ORDER:
                        f = _num_or_none(r.get(f"Spectrum_{k}_{el}"))
                        if f is not None:
                            vals[el] = f
                    if vals:
                        site["spectra"].append(vals)
            else:
                vals = {}
                for el in ELEMENT_ORDER:
                    f = _num_or_none(r.get(el))
                    if f is not None:
                        vals[el] = f
                if vals:
                    site["spectra"].append(vals)
    return sites


def table_rows(sites, raw_complaints: set, log: Dict[str, Any], seen: set) -> List[Dict[str, Any]]:
    rows = []
    for key, s in sites.items():
        src = s["source_file"]
        rid = cri_complaint_id(src, s["fields"].get("complaint_no"), s["fields"].get("report_no"))
        ref = s["refs"][0]
        if rid in raw_complaints:
            log["excluded"].append({"source": src, "row_ref": ref, "outcome": "excluded:raw_report_supersedes",
                                    "reason": f"raw report for {rid} is on disk"})
            continue
        # one spectrum signature per site: drop exact repeats between wide and long tables
        uniq, sigs = [], set()
        for sp in s["spectra"]:
            sig = json.dumps(sorted(sp.items()))
            if sig not in sigs:
                sigs.add(sig)
                uniq.append(sp)
        raw_row = {"source_file": src, **s["fields"]}
        clean, outcome, reasons = clean_row(raw_row, uniq, seen, ELEMENT_ORDER)
        for so in (clean or {}).get("spectrum_outcomes", []):
            log["spectrum_outcomes"][so["outcome"]] += 1
            if so["outcome"] != "kept":
                log["excluded"].append({"source": src, "row_ref": f"{ref}#spectrum{so['index']}",
                                        "outcome": so["outcome"], "reason": "; ".join(so["reasons"])})
        if clean is None:
            log["excluded"].append({"source": src, "row_ref": ref, "outcome": outcome, "reason": "; ".join(reasons)})
            continue
        if outcome.startswith("repaired:garbage") or outcome == "kept:label_dropped_garbage":
            log["excluded"].append({"source": src, "row_ref": ref, "outcome": outcome, "reason": "; ".join(reasons)})
        rows.append(_site_row(
            rid, src, "table", False, _stage(src), s["fields"].get("customer", ""), s["fields"].get("injector_no", ""),
            clean.get("location", ""), s["site_index"], clean, outcome, reasons,
        ))
    return rows


# ---------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--raw", action="append", default=[], help="extra folder with raw CRI reports")
    ap.add_argument("--table", action="append", default=[], help="extra CRI tabular export")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    log: Dict[str, Any] = {
        "inputs": {"raw_reports": [], "tables": []}, "raw_errors": [], "excluded": [],
        "spectrum_outcomes": Counter(),
    }
    seen: set = set()

    raw_entries = discover_raw([Path(p) for p in a.raw])
    raw_rows: List[Dict[str, Any]] = []
    for e in raw_entries:
        rows = load_raw(e, log, seen)
        rel = str(e["path"].relative_to(ROOT)) if e["path"].is_relative_to(ROOT) else str(e["path"])
        log["inputs"]["raw_reports"].append({"path": rel, "origin": e["origin"], "holdout": e["holdout"], "particles": len(rows)})
        raw_rows.extend(rows)
    raw_complaints = {r["report_id"] for r in raw_rows}

    tables = []
    for name in ("EDS_Internal_Report_Particle_Dataset.csv", "EDS_Internal_Report_Particle_Dataset.xlsx", "eds_spectra_clean.csv"):
        p = PRIMARY / name
        if p.exists() and not (name.endswith(".xlsx") and (PRIMARY / name.replace(".xlsx", ".csv")).exists()):
            tables.append(p)
    tables += [Path(t) for t in a.table]
    sites = load_tables(tables, log) if tables else OrderedDict()
    tab_rows = table_rows(sites, raw_complaints, log, seen)

    rows = raw_rows + tab_rows
    with open(out / "cri_sites.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=SITE_FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in SITE_FIELDS})
    n_spec = 0
    with open(out / "cri_spectra.jsonl", "w", encoding="utf-8") as fh:
        for r in rows:
            for i, sp in enumerate(r["_spectra"], start=1):
                n_spec += 1
                fh.write(json.dumps({
                    "site_key": r["site_key"], "report_id": r["report_id"], "spectrum_id": str(i),
                    "values": sp, "location": r["location"], "family_code": r["family_code"],
                    "components": [c for c in r["components"].split("|") if c],
                    "source_kind": r["source_kind"], "holdout": r["holdout"],
                }, ensure_ascii=False) + "\n")

    table_complaints = sorted({r["report_id"] for r in tab_rows})
    missing = [c for c in table_complaints if c not in raw_complaints]
    outcome_counts = Counter(r["clean_outcome"] for r in rows)
    for ex in log["excluded"]:
        if "#spectrum" not in ex["row_ref"]:
            outcome_counts[ex["outcome"]] += 1
    status = "partial" if missing else "complete"
    log["status"] = status
    log["missing_inputs"] = {"raw_reports": missing}
    if missing:
        log["message"] = (
            f"CRI validation uses tabular rows for {len(table_complaints)} of "
            f"{len(set(table_complaints) | raw_complaints)} complaints; "
            f"raw reports missing for {len(missing)} complaints (listed in missing_inputs.raw_reports). "
            "Please supply the CRI report folder (the CRI/0 Km, CRI/Field and CRI/0 Km/Direct tree) to complete validation."
        )
    log["clean_counts"] = dict(outcome_counts)
    log["spectrum_outcomes"] = dict(log["spectrum_outcomes"])
    log["summary"] = {
        "particles": len(rows),
        "particles_with_spectra": sum(1 for r in rows if r["n_spectra"]),
        "spectra": n_spec,
        "particles_with_family": sum(1 for r in rows if r["family_code"] and r["n_spectra"]),
        "particles_with_components": sum(1 for r in rows if r["components"] and r["n_spectra"]),
        "complaints": len({r["report_id"] for r in rows}),
        "holdout_particles": sum(1 for r in rows if r["holdout"]),
        "families": Counter(r["family_code"] for r in rows if r["n_spectra"]).most_common(),
        "components_first": Counter(r["components"].split("|")[0] for r in rows if r["components"] and r["n_spectra"]).most_common(),
        "unresolved_tokens": Counter(t for r in rows for t in r["components_unresolved"].split("|") if t).most_common(30),
    }
    (out / "cri_build_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(json.dumps({"status": status, "clean_counts": log["clean_counts"], "spectrum_outcomes": log["spectrum_outcomes"],
                      **{k: v for k, v in log["summary"].items() if k != "unresolved_tokens"}}, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
