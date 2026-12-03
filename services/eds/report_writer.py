"""
services/eds/report_writer.py
=============================
Writes the reviewed predictions into the analyst's Word report.

* Each particle's "Particle Details" table (Chemistry, Surface coating, Probable injector /
  indirect / pump / external source, Remarks) gets the values from the report editor; the
  cell formatting of the first run is kept. A label row the table does not have is added.
* Particles without a "Particle Details" table are listed in one summary table at the end.
* A closing note says the values are predictions and who reviewed them.

``.docx`` reports are edited in place (everything else is untouched). Legacy ``.doc`` reports
are read with services/eds/doc_binary.py and written as a new ``.docx`` with the same text and
tables (images and page layout of a binary ``.doc`` are not carried over).
"""
from __future__ import annotations

import copy
import io
import re
from datetime import datetime
from typing import Dict, List, Optional

import docx
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from docx.shared import Pt

from services.eds.crin_report_parser import particle_detail_tables

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# editor field -> (label written in a new row / summary column, parser key)
FIELDS = [
    ("chemistry", "Chemistry"),
    ("surface_coating", "Surface coating"),
    ("injector_source", "Probable injector material source"),
    ("indirect_source", "Probable indirect material source"),
    ("pump_source", "Probable source from pump"),
    ("external_source", "Probable external material source"),
    ("remarks", "Remarks"),
]
FIELD_KEYS = [k for k, _ in FIELDS]
# Label of a "Particle Details" row -> field. "Indirect" is checked before "injector": the label
# "Probable Indirect material source" also contains "direct material source".
LABEL_RULES = [
    ("indirect_source", re.compile(r"indirect", re.I)),
    ("injector_source", re.compile(r"probable\s*injector|direct\s*material\s*source|^direct\s*source", re.I)),
    ("pump_source", re.compile(r"source\s*from\s*pump|\bpump\b", re.I)),
    ("external_source", re.compile(r"probable\s*external|external\s*material", re.I)),
    ("chemistry", re.compile(r"^chemistry", re.I)),
    ("surface_coating", re.compile(r"surfac|coating", re.I)),
    ("remarks", re.compile(r"^remarks?", re.I)),
]


def field_of(label: str):
    label = re.sub(r"\s+", " ", label or "").strip()
    return next((k for k, rx in LABEL_RULES if rx.search(label)), None)


def _value_cell(tcs, i):
    j = i + 1
    while j < len(tcs) and _text(tcs[j]) == _text(tcs[i]):  # horizontally repeated label cells
        j += 1
    return tcs[j] if j < len(tcs) else None


def read_detail_table(tbl) -> Dict[str, str]:
    """Current values of one "Particle Details" table, by field."""
    out: Dict[str, str] = {}
    for tr in tbl.findall(W + "tr"):
        tcs = tr.findall(W + "tc")
        for i, tc in enumerate(tcs):
            key = field_of(_text(tc))
            if key is None:
                continue
            cell = _value_cell(tcs, i)
            if key not in out and cell is not None:
                lines = [re.sub(r"\s+", " ", _text(p)) for p in cell.findall(W + "p")]
                out[key] = ", ".join(x for x in lines if x)
            break
    return out


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(W + "t")).strip()


def _as_text(value) -> str:
    if isinstance(value, (list, tuple)):
        return ", ".join(str(v).strip() for v in value if str(v).strip())
    return str(value or "").strip()


def _set_cell(tc, value: str) -> None:
    """Replace the text of a table cell, keeping the paragraph and run formatting of its first run."""
    paras = tc.findall(W + "p")
    if not paras:
        paras = [parse_xml(f'<w:p xmlns:w="{W[1:-1]}"/>')]
        tc.append(paras[0])
    p = paras[0]
    for extra in paras[1:]:
        tc.remove(extra)
    runs = p.findall(W + "r")
    rpr = runs[0].find(W + "rPr") if runs else None
    for child in list(p):
        if child.tag != W + "pPr":
            p.remove(child)
    r = parse_xml(f'<w:r xmlns:w="{W[1:-1]}"/>')
    if rpr is not None:
        r.append(copy.deepcopy(rpr))
    lines = value.split("\n") if value else [""]
    for i, line in enumerate(lines):
        if i:
            r.append(parse_xml(f'<w:br xmlns:w="{W[1:-1]}"/>'))
        t = parse_xml(f'<w:t xmlns:w="{W[1:-1]}" xml:space="preserve"/>')
        t.text = line
        r.append(t)
    p.append(r)


def _fill_detail_table(tbl, fields: Dict[str, str]) -> List[str]:
    """Write the fields into one "Particle Details" table; returns the fields that were added as new rows."""
    done = set()
    rows = tbl.findall(W + "tr")
    for tr in rows:
        tcs = tr.findall(W + "tc")
        for i, tc in enumerate(tcs):
            key = field_of(_text(tc))
            if key is None:
                continue
            cell = _value_cell(tcs, i)
            if key in fields and key not in done and cell is not None:
                _set_cell(cell, fields[key])
                done.add(key)
            break
    added = []
    template = next((tr for tr in reversed(rows) if len(tr.findall(W + "tc")) >= 2), None)
    for key, label in FIELDS:
        if key in fields and key not in done and template is not None:
            new = copy.deepcopy(template)
            tcs = new.findall(W + "tc")
            _set_cell(tcs[0], label)
            for tc in tcs[1:]:
                _set_cell(tc, fields[key])
            tbl.append(new)
            added.append(key)
    return added


def _body_from_doc(data: bytes):
    """A python-docx Document holding the text and tables of a binary .doc report."""
    from services.eds.doc_binary import doc_to_docx
    import zipfile

    xml = zipfile.ZipFile(io.BytesIO(doc_to_docx(data))).read("word/document.xml")
    src = parse_xml(xml)
    d = docx.Document()
    body = d.element.body
    sect = body.find(W + "sectPr")
    for child in list(body):
        if child is not sect:
            body.remove(child)
    # Keep each page of the .doc as one block (w:sdt / w:sdtContent), as in the parser's view of
    # the report: the "Site of Interest" caption and the tables of a page stay together, so the
    # written file is grouped into particles exactly like the uploaded one.
    ns = W[1:-1]
    first = True
    for page in src.find(W + "body"):
        if not first:
            body.insert(body.index(sect), parse_xml(f'<w:p xmlns:w="{ns}"><w:r><w:br w:type="page"/></w:r></w:p>'))
        first = False
        block = parse_xml(f'<w:sdt xmlns:w="{ns}"><w:sdtPr/><w:sdtContent/></w:sdt>')
        content = block.find(W + "sdtContent")
        for el in (list(page) if page.tag == W + "sdt" else [page]):
            el = copy.deepcopy(el)
            if el.tag == W + "tbl":
                _make_valid_table(el)
            content.append(el)
        if len(content):
            body.insert(body.index(sect), block)
    return d


def _make_valid_table(tbl) -> None:
    """Add the table properties, grid and borders Word requires (the internal XML has none)."""
    ncols = max((len(tr.findall(W + "tc")) for tr in tbl.findall(W + "tr")), default=1)
    ns = W[1:-1]
    borders = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                      for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    tbl.insert(0, parse_xml(f'<w:tblGrid xmlns:w="{ns}">' + '<w:gridCol w:w="2400"/>' * ncols + '</w:tblGrid>'))
    tbl.insert(0, parse_xml(f'<w:tblPr xmlns:w="{ns}"><w:tblW w:w="0" w:type="auto"/><w:tblBorders>{borders}</w:tblBorders></w:tblPr>'))


SUMMARY_TITLE = "EDAX prediction summary"


def _add_summary(d, particles: List[Dict]) -> None:
    """One table: a title row (``SUMMARY_TITLE``, which the report parsers skip), a header row,
    then one row per particle."""
    t = d.add_table(rows=2, cols=1 + len(FIELDS))
    _make_borders(t)
    title = t.rows[0].cells[0].merge(t.rows[0].cells[-1])
    title.text = SUMMARY_TITLE
    title.paragraphs[0].runs[0].bold = True
    hdr = t.rows[1].cells
    hdr[0].text = "Particle"
    for i, (_, label) in enumerate(FIELDS, start=1):
        hdr[i].text = label
    for p in particles:
        cells = t.add_row().cells
        cells[0].text = str(p.get("label") or p.get("key"))
        for i, (key, _) in enumerate(FIELDS, start=1):
            cells[i].text = _as_text(p["fields"].get(key))
    for row in t.rows:
        for c in row.cells:
            for par in c.paragraphs:
                for run in par.runs:
                    run.font.size = Pt(8)


def _make_borders(table) -> None:
    ns = W[1:-1]
    borders = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                      for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    table._tbl.tblPr.append(parse_xml(f'<w:tblBorders xmlns:w="{ns}">{borders}</w:tblBorders>'))


def write_report(filename: str, data: bytes, particles: List[Dict], reviewer: str,
                 workspace: str, when: Optional[datetime] = None) -> bytes:
    """Return the filled report as .docx bytes.

    particles: [{"key": <particle index in the report or None>, "label": "Particle 1",
                 "fields": {field: str | [str, ...]}}] with fields from FIELD_KEYS.
    """
    when = when or datetime.now()
    d = _body_from_doc(data) if filename.lower().endswith(".doc") else docx.Document(io.BytesIO(data))
    tables = particle_detail_tables(d.element.body)
    unplaced = []
    for p in particles:
        fields = {k: _as_text(v) for k, v in (p.get("fields") or {}).items() if k in FIELD_KEYS}
        tbl = tables.get(p.get("key")) if p.get("key") is not None else None
        if tbl is None:
            unplaced.append({**p, "fields": fields})
        else:
            _fill_detail_table(tbl, fields)
    if unplaced:
        _add_summary(d, unplaced)
    note = d.add_paragraph()
    run = note.add_run(f"Prediction by Dhatu Bodh EDAX ({workspace.upper()}), reviewed by "
                       f"{reviewer.strip() or 'not stated'}, {when.strftime('%Y-%m-%d %H:%M')}.")
    run.italic = True
    run.font.size = Pt(8)
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


def output_name(filename: str) -> str:
    stem = re.sub(r"\.(docx?|DOCX?)$", "", filename).strip() or "report"
    return f"{stem} - EDAX predictions.docx"
