"""
services/eds/report_sites.py
============================
Particle grouping and particle location for uploaded CRI and CRIN Word reports.

The generic extractor (services/eds/extractor.py) names every EDS table page
"Particle #N", so one analyst particle that spans several AZtec pages
("Site of Interest 2", "Site of Interest 2.1", ...) was split into several
particles and the headline used only one page of its spectra. The historic
particle model is trained on the analyst grouping produced by
services/eds/crin_report_parser.py, so the live path uses the same parser to
assign each extracted spectrum to its analyst particle, and reads the
"Location of particle" header field when the extractor found none.

Only .docx bytes are handled; any other input, or a report the parser cannot
read, leaves the extractor grouping unchanged.
"""
from __future__ import annotations

import io
import logging
import zipfile
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

MATCH_L1 = 0.6  # wt% (summed over shared elements) for a spectrum to count as the same row


def _l1(a: Dict[str, float], b: Dict[str, float]) -> float:
    keys = (set(a) | set(b)) - {"Total"}
    return sum(abs(float(a.get(k, 0.0) or 0.0) - float(b.get(k, 0.0) or 0.0)) for k in keys)


def _numeric(sp: Dict[str, Any]) -> Dict[str, float]:
    vals = sp.get("values", sp) if isinstance(sp, dict) else {}
    out = {}
    for k, v in (vals or {}).items():
        try:
            out[k] = max(0.0, float(v))
        except (TypeError, ValueError):
            continue
    return out


def apply_report_sites(file_bytes: bytes, spectra: List[Dict[str, Any]],
                       metadata: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Set ``spectra_details[i]["site_name"]`` from the analyst particle grouping (in place).

    Returns a summary dict when the grouping was applied, else None.
    """
    if not file_bytes or not file_bytes.startswith(b"PK") or not spectra:
        return None
    try:
        from services.eds.crin_report_parser import parse_report
        parsed = parse_report(io.BytesIO(file_bytes))
    except (zipfile.BadZipFile, KeyError, ValueError, OSError) as err:
        log.info("CRIN site grouping skipped: %s", err)
        return None
    particles = [p for p in parsed.get("particles", []) if p.get("spectra")]
    if len(particles) < 1:
        return None
    rows = [(i, _numeric(s)) for i, p in enumerate(particles) for s in p["spectra"]]

    details = metadata.setdefault("spectra_details", [])
    while len(details) < len(spectra):
        details.append({})
    assigned = 0
    site_of: List[Optional[int]] = []
    for sp in spectra:
        vals = _numeric(sp)
        best = min(rows, key=lambda r: _l1(vals, r[1])) if rows else None
        if best is not None and _l1(vals, best[1]) <= MATCH_L1:
            site_of.append(best[0])
            assigned += 1
        else:
            site_of.append(None)
    # only regroup when (nearly) every spectrum was matched; a partial match would mix groupings
    if assigned < max(1, int(0.9 * len(spectra))):
        return None
    last = None
    for i, s in enumerate(site_of):
        s = s if s is not None else last
        last = s
        if s is None:
            continue
        p = particles[s]
        details[i] = {**details[i], "site_name": f"Particle {p.get('index', s + 1)}",
                      "page_site_name": details[i].get("site_name")}
    meta = parsed.get("meta", {})
    rep = metadata.setdefault("report_metadata", {})
    if meta.get("location") and not (rep.get("location") or metadata.get("location")):
        rep["location"] = meta["location"]
    return {"particles": len({s for s in site_of if s is not None}), "matched": assigned,
            "spectra": len(spectra), "location": rep.get("location") or metadata.get("location") or ""}
