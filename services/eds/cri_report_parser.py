"""
services/eds/cri_report_parser.py
=============================
Adapter that reads one raw CRI analyst report into the same shape as
``services/eds/crin_report_parser.parse_report``::

    {"meta": {header, location, customer, injector_no, report_no, complaint_no, report_date},
     "particles": [{"index", "site_name", "spectra": [{"spectrum_id", "values"}], "labels": {...}}],
     "source_kind": "raw_docx" | "raw_pdf"}

* ``.docx``: labels (Chemistry, Probable injector source ...) come from
  ``crin_report_parser.parse_report`` (template-generic table classifier).
  Spectra come from the same parser; when it finds none (tables inside
  pictures or nested text boxes), the analyzer's own extractor
  (``services/eds/extractor.py``) is used, grouped by site.
* ``.pdf``: spectra from ``services/eds/extractor.py`` (PyMuPDF); labels from
  the PDF text with the row names the reports use. Unlabelled when absent.
* ``.doc``: convert first with ``training/convert_doc_to_docx.ps1``.

Labels are returned raw; normalisation is ``rule_engine/historic_labels.py``.
"""
from __future__ import annotations

import re
import warnings
from collections import OrderedDict
from pathlib import Path
from typing import Any, Dict, List

warnings.filterwarnings("ignore")

_LABEL_ROWS = {
    "chemistry": r"chemistry",
    "surface_coating": r"surfac\w*\s*coating",
    "injector_source": r"probable\s*injector\s*source",
    "indirect_source": r"probable\s*indirect\s*source",
    "external_source": r"probable\s*external\s*source",
}


def _extractor_particles(path: Path) -> List[Dict[str, Any]]:
    from services.eds.extractor import extract_all_spectra_from_file

    spectra, _els, meta = extract_all_spectra_from_file(path)
    sites: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()
    details = meta.get("spectra_details") or []
    for i, vals in enumerate(spectra):
        d = details[i] if i < len(details) else {}
        site = d.get("site_name") or "Site 1"
        p = sites.setdefault(site, {"index": len(sites) + 1, "site_name": site, "spectra": [], "labels": {}})
        p["spectra"].append({"spectrum_id": str(d.get("spectrum_id") or i + 1), "values": dict(vals)})
        if d.get("chemistry") and "chemistry" not in p["labels"]:
            p["labels"]["chemistry"] = d["chemistry"]
        if d.get("surface_coating") and "surface_coating" not in p["labels"]:
            p["labels"]["surface_coating"] = d["surface_coating"]
    return list(sites.values()), meta


def _pdf_text_labels(path: Path) -> Dict[str, str]:
    import fitz  # PyMuPDF

    doc = fitz.open(str(path))
    lines = [ln.strip() for pg in doc for ln in pg.get_text().splitlines()]
    out: Dict[str, str] = {}
    for key, rx in _LABEL_ROWS.items():
        pat = re.compile(r"^\s*" + rx + r"\s*[:\-]?\s*(.*)$", re.I)
        for i, ln in enumerate(lines):
            m = pat.match(ln)
            if not m:
                continue
            val = m.group(1).strip(" :")
            j = i + 1
            while not val and j < len(lines) and j <= i + 3:
                val = lines[j].strip(" :")
                j += 1
            if val:
                out[key] = val
                break
    return out


def parse_cri_report(path: Path) -> Dict[str, Any]:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".docx":
        from services.eds.crin_report_parser import parse_report

        rep = parse_report(path)
        particles = [p for p in rep["particles"]]
        if sum(len(p["spectra"]) for p in particles) == 0:
            try:
                ext_particles, _meta = _extractor_particles(path)
            except Exception:
                ext_particles = []
            labelled = [p for p in particles if p.get("labels")]
            for k, ep in enumerate(ext_particles):
                if k < len(labelled):
                    merged = dict(labelled[k]["labels"])
                    merged.update({kk: vv for kk, vv in ep["labels"].items() if kk not in merged})
                    ep["labels"] = merged
            particles = ext_particles or particles
        return {"meta": rep["meta"], "particles": particles, "source_kind": "raw_docx"}
    if suffix == ".pdf":
        particles, meta = _extractor_particles(path)
        labels = _pdf_text_labels(path)
        for p in particles:
            for k, v in labels.items():
                p["labels"].setdefault(k, v)
        rm = meta.get("report_metadata") or {}
        header_meta = {
            "header": "",
            "location": meta.get("location") or rm.get("location", ""),
            "customer": meta.get("customer") or rm.get("customer", ""),
            "injector_no": rm.get("injector_no", ""),
            "report_no": meta.get("report_no") or rm.get("report_no", ""),
            "complaint_no": meta.get("complaint_no") or rm.get("complaint_no", ""),
        }
        return {"meta": header_meta, "particles": particles, "source_kind": "raw_pdf"}
    raise ValueError(f"unsupported report type {path.suffix} (convert .doc with training/convert_doc_to_docx.ps1)")
