"""
training/build_crin_historic_dataset.py
=======================================
Build the labelled CRIN historic dataset from the analysts' own EDS reports.

Input : data/crin_reports_raw/ (.doc and .docx)
        Falls back to data/crin_reports_docx/ for existing converted datasets.
Output: data/historic/crin_spectra.jsonl   one row per EDS spectrum
        data/historic/crin_sites.csv       one row per particle
        data/historic/build_log.json       counts + skipped/failed files

Only EDS reports are used: a report of another analysis method (infrared
spectroscopy) is recognised by its header title, or by its result tables when it has no EDS spectrum
table. A report that contains EDS spectrum tables is an EDS report and kept.

Labels per particle come from the "Particle Details" tables written by the
analyst (Chemistry, Surface coating, Probable injector / indirect / external
source) and are normalised by crin_engine/historic_labels.py.

Usage:  python training/build_crin_historic_dataset.py
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import warnings
from collections import Counter
from pathlib import Path

warnings.filterwarnings("ignore")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from services.eds.crin_report_parser import parse_report  # noqa: E402
from crin_engine.historic_labels import (  # noqa: E402
    looks_like_component_list,
    normalize_chemistry,
    normalize_location,
    parse_component_sources,
)

SRC = ROOT / "data" / "crin_reports_raw"
CONVERTED_SRC = ROOT / "data" / "crin_reports_docx"
OUT = ROOT / "data" / "historic"

# result tables of infrared-spectroscopy reports (no EDS spectra)
_NON_EDS_RESULT = re.compile(r"FTIR\s+Report|Functional\s+Group|FTIR\s+Library", re.I)
_NON_EDS_TITLE = "FTIR"


def complaint_id(name: str, header: str) -> str:
    """Stable complaint key (e.g. 'CRIN.I.23-49') used for report-level CV splits."""
    for src in (header, name):
        m = re.search(r"CRI(?:N)?[\s.\-]*I?[\s.\-]*(\d{2})\s*[.\-]+\s*(\d{1,3})\b", src, re.I)
        if m:
            return f"CRIN.I.{m.group(1)}-{int(m.group(2)):02d}"
    return "UNK:" + name[:40]


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    source = SRC if SRC.is_dir() else CONVERTED_SRC
    files = sorted(p for p in source.rglob("*") if p.is_file() and p.suffix.lower() in {".doc", ".docx"})
    if not files:
        print(f"No Word reports in {source}", file=sys.stderr)
        return 1
    log = {"non_eds_skipped": [], "no_spectra": [], "errors": [], "duplicates": [], "kept": []}
    seen_spectra: dict = {}
    spectra_rows, site_rows = [], []

    for f in files:
        rel = str(f.relative_to(source))
        if "peek" in f.name.lower():
            log["duplicates"].append([rel, "peek copy"])
            continue
        try:
            rep = parse_report(f)
        except Exception as e:  # unreadable Word report
            log["errors"].append([rel, str(e)[:120]])
            continue
        header = rep["meta"].get("header", "")
        n_spec = sum(len(p["spectra"]) for p in rep["particles"])
        if _NON_EDS_TITLE in header[:400].upper():
            log["non_eds_skipped"].append(rel)
            continue
        if n_spec == 0:
            if _NON_EDS_RESULT.search(json.dumps(rep["particles"])) or _NON_EDS_TITLE in header.upper():
                log["non_eds_skipped"].append(rel)
            else:
                log["no_spectra"].append(rel)
            continue

        rid = complaint_id(f.name, header)
        stage = "Field" if rel.startswith("CRIN\\Field") or "/Field/" in rel else "0 Km"
        loc_raw = rep["meta"].get("location", "")
        location = normalize_location(loc_raw) if loc_raw else normalize_location(f.name)
        kept_any = False

        for p in rep["particles"]:
            if not p["spectra"]:
                continue
            # Duplicate particle (same spectra already ingested from an
            # "Updated"/"EDAX"/"Copy" twin of the same complaint)
            sig = hashlib.sha1(json.dumps([s["values"] for s in p["spectra"]], sort_keys=True).encode()).hexdigest()
            if sig in seen_spectra:
                log["duplicates"].append([rel, p["index"], seen_spectra[sig]])
                continue
            seen_spectra[sig] = rel
            kept_any = True

            lab = p["labels"]
            chem_raw = (lab.get("chemistry") or "").strip()
            inj_raw = (lab.get("injector_source") or "").strip()
            coat_raw = (lab.get("surface_coating") or "").strip()
            ind_raw = (lab.get("indirect_source") or "").strip()
            if looks_like_component_list(chem_raw):
                # Template without a chemistry row: every value sits one row
                # up, so 'Chemistry' holds the source list and 'Surfacing
                # coating' holds the NaP station.
                if not parse_component_sources(inj_raw):
                    inj_raw = chem_raw
                if re.search(r"station|\d+\.\d", coat_raw, re.I):
                    ind_raw, coat_raw = coat_raw, ""
                chem_raw = ""
            chem = normalize_chemistry(chem_raw)
            comps = parse_component_sources(inj_raw)
            site_key = f"{rid}|{Path(rel).stem[:60]}|{p['index']}"
            site_rows.append({
                "site_key": site_key, "report_id": rid, "file": rel, "stage": stage,
                "customer": rep["meta"].get("customer", ""), "injector_no": rep["meta"].get("injector_no", ""),
                "location_raw": loc_raw, "location": location, "particle_index": p["index"],
                "n_spectra": len(p["spectra"]),
                "chemistry_raw": chem_raw, "chemistry_class": chem["class"], "family_code": chem["family_code"],
                "surface_coating": coat_raw,
                "injector_source_raw": inj_raw,
                "components": "|".join(c["component_id"] for c in comps),
                "components_uncertain": "|".join(c["component_id"] for c in comps if c["uncertain"]),
                "indirect_source_raw": ind_raw,
                "external_source_raw": lab.get("external_source", ""),
                "length_um": lab.get("length_um", ""), "width_um": lab.get("width_um", ""),
            })
            for s in p["spectra"]:
                spectra_rows.append({
                    "site_key": site_key, "report_id": rid, "spectrum_id": s["spectrum_id"],
                    "values": s["values"], "location": location, "stage": stage,
                    "chemistry_class": chem["class"], "family_code": chem["family_code"],
                    "components": [c["component_id"] for c in comps],
                })
        if kept_any:
            log["kept"].append(rel)

    with open(OUT / "crin_spectra.jsonl", "w", encoding="utf-8") as fh:
        for r in spectra_rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    with open(OUT / "crin_sites.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(site_rows[0].keys()))
        w.writeheader()
        w.writerows(site_rows)

    labelled = [r for r in site_rows if r["chemistry_class"] not in ("UNLABELLED", "OTHER")]
    summary = {
        "files": len(files), "kept_reports": len(log["kept"]),
        "non_eds_skipped": len(log["non_eds_skipped"]), "no_spectra": len(log["no_spectra"]),
        "duplicates": len(log["duplicates"]), "errors": len(log["errors"]),
        "particles": len(site_rows), "spectra": len(spectra_rows),
        "particles_with_chemistry": len(labelled),
        "particles_with_components": sum(1 for r in site_rows if r["components"]),
        "complaints": len({r["report_id"] for r in site_rows}),
        "chemistry_classes": Counter(r["chemistry_class"] for r in site_rows).most_common(),
        "components_first": Counter(r["components"].split("|")[0] for r in site_rows if r["components"]).most_common(),
    }
    log["summary"] = summary
    (OUT / "build_log.json").write_text(json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
