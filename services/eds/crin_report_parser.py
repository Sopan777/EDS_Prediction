"""
services/eds/crin_report_parser.py
==============================
Document-order parser for historic CRIN EDS reports (.doc and .docx).

The analyst's report is a sequence of blocks exported from AZtec + Word:

    [header table]  ->  [Particle Details 1]  ->  [spectrum table(s) of particle 1]
                    ->  [Particle Details 2]  ->  [spectrum table(s) of particle 2] ...

Tables can live inside text boxes, so every <w:tbl> in document order is
visited (python-docx only sees top-level tables). Each spectrum table is
assigned to the closest preceding Particle Details block. Single-spectrum
"Element | Weight% | Atomic%" tables duplicate rows of the summary tables and
are only used when a particle has no summary table.
"""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

ELEMENTS = set(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr "
    "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm "
    "Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U".split()
)
_STAT = re.compile(r"^(mean|std\.?\s*dev\w*\.?|max\.?|min\.?|sum|average|sigma)$", re.I)
_NUM = re.compile(r"^-?\d+(?:[.,]\d+)?$")


def _cell_text(tc) -> str:
    parts = []
    for p in tc.iter(W + "p"):
        t = "".join(x.text or "" for x in p.iter(W + "t"))
        if t.strip():
            parts.append(t.strip())
    return "\n".join(parts)


def _table_rows(tbl) -> List[List[str]]:
    rows = []
    for tr in tbl.findall(W + "tr"):
        rows.append([_cell_text(tc) for tc in tr.findall(W + "tc")])
    return rows


def _to_float(s: str) -> Optional[float]:
    s = s.strip().replace(",", ".")
    if _NUM.match(s):
        return float(s)
    return None


def _parse_spectrum_table(rows: List[List[str]]) -> Optional[List[Dict]]:
    """Multi-spectrum AZtec table: header 'Spectrum | [In stats.] | C | O | ... | [Total]'."""
    for hi, row in enumerate(rows):
        if not row:
            continue
        first = row[0].replace("\n", " ").strip().lower()
        if not first.startswith("spectrum"):
            continue
        header = [c.strip() for c in row]
        el_cols = [(i, h) for i, h in enumerate(header) if h in ELEMENTS]
        if len(el_cols) < 2:
            continue
        out = []
        for r in rows[hi + 1:]:
            if not r or not r[0].strip():
                continue
            label = r[0].strip()
            if _STAT.match(label.rstrip(".")) or _STAT.match(label):
                continue
            vals = {}
            for i, el in el_cols:
                if i < len(r):
                    v = _to_float(r[i])
                    if v is not None:
                        vals[el] = max(0.0, v)
            if len(vals) >= 2 and sum(vals.values()) > 50:
                out.append({"spectrum_id": re.sub(r"(?i)spectrum\s*", "", label), "values": vals})
        return out or None
    return None


def _parse_single_table(rows: List[List[str]]) -> Optional[Dict]:
    """'Element | Weight% | Atomic%' table for one spectrum."""
    if not rows or not rows[0] or not rows[0][0].strip().lower().startswith("element"):
        return None
    hdr = [c.lower() for c in rows[0]]
    wi = next((i for i, h in enumerate(hdr) if "weight" in h or "wt" in h), None)
    if wi is None:
        return None
    vals = {}
    for r in rows[1:]:
        if len(r) <= wi:
            continue
        sym = r[0].strip().split(" ")[0]
        if sym in ELEMENTS:
            v = _to_float(r[wi])
            if v is not None:
                vals[sym] = max(0.0, v)
    return {"spectrum_id": "single", "values": vals} if len(vals) >= 2 else None


_KEYS = [
    ("chemistry", re.compile(r"^chemistry", re.I)),
    ("surface_coating", re.compile(r"surfac|coating", re.I)),
    ("injector_source", re.compile(r"probable\s*injector|direct\s*material\s*source|^direct\s*source", re.I)),
    ("indirect_source", re.compile(r"probable\s*indirect|indirect\s*material", re.I)),
    ("pump_source", re.compile(r"source\s*from\s*pump", re.I)),
    ("external_source", re.compile(r"probable\s*external|external\s*material", re.I)),
    ("remarks", re.compile(r"^remarks?", re.I)),
    ("length_um", re.compile(r"^length", re.I)),
    ("width_um", re.compile(r"^width", re.I)),
]


def _parse_particle_table(rows: List[List[str]]) -> Optional[Dict]:
    flat = " ".join(" ".join(r) for r in rows).lower()
    if "chemistry" not in flat or "source" not in flat:
        return None
    meta: Dict[str, str] = {}
    for r in rows:
        cells = [c.strip() for c in r]
        i = 0
        while i < len(cells):
            label = re.sub(r"\s+", " ", cells[i])
            for key, rx in _KEYS:
                if rx.search(label):
                    # value: next non-identical cell in the row
                    j = i + 1
                    while j < len(cells) and cells[j] == cells[i]:
                        j += 1
                    val = cells[j] if j < len(cells) else ""
                    if any(rx2.search(re.sub(r"\s+", " ", val)) for _, rx2 in _KEYS):
                        val = ""
                    if key not in meta or not meta[key]:
                        meta[key] = re.sub(r"[ \t]+", " ", val.replace("\n", ", ")).strip(" ,")
                    i = j
                    break
            i += 1
    return meta


# "Site: Site of Interest 3.1" is directly followed by the AZtec timestamp
# ("10-Oct-23 ...") without a separator in the extracted text.
_SITE_RX = re.compile(r"Site:\s*Site\s*of\s*Interest\s*(\d+?)(?:\.\d+?)?(?=\d{1,2}-[A-Za-z]{3}-\d{2}|[^\d.]|$)", re.I)


def _classify_tables(container, with_elements: bool = False) -> List[tuple]:
    """Return [(kind, payload)] for the meaningful tables inside ``container``
    in document order. Layout tables that merely wrap other recognised tables
    are skipped so nothing is counted twice. ``with_elements`` adds the
    ``w:tbl`` element as a third item (used by services/eds/report_writer.py)."""
    tables = list(container.iter(W + "tbl"))
    kinds = {}
    for t in tables:
        rows = _table_rows(t)
        if rows and rows[0] and rows[0][0].startswith("EDAX prediction summary"):
            continue  # written by services/eds/report_writer.py, not an analyst table
        st = _parse_spectrum_table(rows) if not t.findall(".//" + W + "tbl") else None
        if st:
            kinds[t] = ("S", st)
            continue
        sg = _parse_single_table(rows) if not t.findall(".//" + W + "tbl") else None
        if sg:
            kinds[t] = ("1", sg)
            continue
        pm = _parse_particle_table(rows)
        if pm is not None:
            kinds[t] = ("P", pm)
    out = []
    for t in tables:
        if t not in kinds:
            continue
        kind = kinds[t][0]
        descendants = [d for d in t.findall(".//" + W + "tbl") if d in kinds]
        if descendants and (kind != "P" or any(kinds[d][0] in ("P", "S") for d in descendants)):
            continue  # wrapper
        out.append((*kinds[t], t) if with_elements else kinds[t])
    return out


def particle_detail_tables(body) -> Dict[int, object]:
    """Particle key -> the ``w:tbl`` of its "Particle Details" table, grouped exactly as
    ``parse_report`` groups particles (same keys as ``parse_report(...)["particles"][i]["index"]``)."""
    blocks = []
    current_site = 0
    for child in body:
        found = _classify_tables(child, with_elements=True)
        if not found:
            continue
        txt = "".join(x.text or "" for x in child.iter(W + "t"))
        m = _SITE_RX.search(txt)
        if m:
            current_site = int(m.group(1))
        for kind, payload, el in found:
            blocks.append((current_site, kind, payload, el))
    has_sites = any(s for s, _, _, _ in blocks)
    out: Dict[int, object] = {}
    labels: Dict[int, Dict] = {}
    seq = 0
    for site, kind, payload, el in blocks:
        if not has_sites and kind == "P":
            seq += 1
        key = site if has_sites else seq
        if kind == "P" and (key not in out or not labels[key].get("chemistry")):
            out[key], labels[key] = el, payload
    return out


def parse_report(path: Path) -> Dict:
    if isinstance(path, (str, Path)) and Path(path).suffix.lower() == ".doc":
        from services.eds.doc_binary import doc_to_docx

        path = io.BytesIO(doc_to_docx(Path(path).read_bytes()))
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("word/document.xml"))
    body = root.find(W + "body")
    header_rows: List[List[str]] = []
    first = body.find(".//" + W + "tbl")
    if first is not None:
        header_rows = _table_rows(first)

    # Each top-level body child is a page block exported from AZtec
    # ("Site: Site of Interest N[.m]"). Sub-sites N.m belong to particle N.
    blocks = []  # (site_key, kind, payload)
    current_site = 0
    for child in body:
        found = _classify_tables(child)
        if not found:
            continue
        txt = "".join(x.text or "" for x in child.iter(W + "t"))
        m = _SITE_RX.search(txt)
        if m:
            current_site = int(m.group(1))
        for kind, payload in found:
            blocks.append((current_site, kind, payload))

    header_text = "\n".join(" | ".join(r) for r in header_rows)
    meta = {"header": header_text}
    for key, rx in [("location", r"location\s*of\s*particle"), ("customer", r"external\s*customer"),
                    ("injector_no", r"(?:injector|part)\s*no"), ("report_no", r"report\s*no"),
                    ("complaint_no", r"complaint\s*no"), ("report_date", r"report\s*date")]:
        for r in header_rows:
            for i, c in enumerate(r):
                if re.search(rx, c, re.I):
                    vals = [x for x in r[i + 1:] if x.strip() and x.strip() != c.strip()]
                    if vals and key not in meta:
                        meta[key] = vals[0].strip(" :")
    # Group by site number. If a report has no AZtec site captions at all,
    # fall back to "each Particle Details block starts a new particle".
    has_sites = any(s for s, _, _ in blocks)
    groups: Dict[int, Dict] = {}
    seq = 0
    for site, kind, payload in blocks:
        if not has_sites and kind == "P":
            seq += 1
        key = site if has_sites else seq
        g = groups.setdefault(key, {"labels": {}, "spectra": [], "singles": [], "index": key})
        if kind == "P":
            if not g["labels"] or not g["labels"].get("chemistry"):
                g["labels"] = payload
        elif kind == "S":
            g["spectra"].extend(payload)
        else:
            g["singles"].append(payload)

    # A single labelled particle with several sites: the label applies to all.
    labelled = [g for g in groups.values() if g["labels"].get("chemistry") or g["labels"].get("injector_source")]
    single_particle = re.search(r"of\s*0?1\s*particles?\b", header_text, re.I)
    if len(labelled) == 1 and (single_particle or len(groups) == 1):
        for g in groups.values():
            if not g["labels"]:
                g["labels"] = dict(labelled[0]["labels"])

    out = []
    for _, p in sorted(groups.items()):
        spectra = p["spectra"] or p["singles"]
        uniq, seen = [], set()
        for s in spectra:
            key = tuple(sorted((k, round(v, 2)) for k, v in s["values"].items()))
            if key in seen:
                continue
            seen.add(key)
            uniq.append(s)
        if uniq or p["labels"]:
            out.append({"labels": p["labels"], "spectra": uniq, "index": p["index"]})
    return {"meta": meta, "particles": out,
            "pattern": "".join(k for _, k, _ in blocks)}
