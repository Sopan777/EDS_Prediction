"""
services/reports/editor.py
==========================
Builds the report-editor form: one entry per particle with, for every field of the analyst's
"Particle Details" table, the predicted value (``predicted``), the value already in the report
(``original``, the exact cell text; ``report`` is the same text as one string) and the starting
value of the form.

Predictions are applied by default: the starting value is the prediction whenever there is
one, and ``changed`` says whether that differs from the report's own text. A field without a
prediction (surface coating, pump source, remarks, or a material the model is not sure about)
keeps the report's text. The editor lets the user cancel any change, which restores
``original``. The editor's values replace every cell on download (services/eds/report_writer.py).
"""
from __future__ import annotations

import io
import re
from functools import lru_cache
from typing import Any, Dict, List, Optional

from services.eds.report_writer import FIELD_KEYS

LIST_FIELDS = ("injector_source", "external_source")
_PLACEHOLDER = re.compile(r"^[\s?'‘’`\-–—.]*$|^\s*(n\.?\s*a\.?|nil|none)\s*\.?\s*$", re.I)
_SITE = re.compile(r"^\s*Particle\s+(\d+)\s*$", re.I)


def _filled(text: Optional[str]) -> bool:
    return bool(text) and not _PLACEHOLDER.match(text)


def _split(text: str) -> List[str]:
    return [p.strip(" .") for p in re.split(r"[,;\n]|\s\d\.\s", text or "") if p.strip(" .")]


def _names(cands, limit=3) -> List[str]:
    out = []
    for c in cands or []:
        if not isinstance(c, dict):
            continue
        n = c.get("name") or c.get("display_name")
        if not n or n in out:
            continue
        if c.get("share") == 0.0 and c.get("compatibility", 0) in (0, 0.0, None):
            continue
        out.append(n)
        if len(out) >= limit:
            break
    return out


def _chemistry(block: Dict[str, Any]) -> str:
    fam = block.get("materialFamily") or ""
    if not fam or fam.lower().startswith(("unknown", "not available")):
        return ""
    grade = block.get("gradeHint") or ""
    return f"{fam} ({grade})" if grade and grade not in fam and "(" not in fam else fam


def _predicted(block: Dict[str, Any], payload: Dict[str, Any]) -> Dict[str, Any]:
    ext = [s.get("name") for s in ((block.get("externalSourcePrediction") or {}).get("sources") or [])[:3] if s.get("name")]
    ind = ((payload.get("indirectSourcePrediction") or {}).get("topIndirectSource") or {}).get("partName") or ""
    external_material = bool(block.get("isExternal"))
    return {
        "chemistry": _chemistry(block),
        "surface_coating": "",
        "injector_source": ["Nil"] if external_material else _names(block.get("candidateComponents")),
        "indirect_source": ind,
        "pump_source": "",
        "external_source": ext,
        "remarks": "",
    }


def _predicted_particles(workspace: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[(site label, predicted fields, decision)] from an /api/analyze or /api/crin/analyze result."""
    out = []
    parts = [p for p in (payload.get("particles") or []) if isinstance(p, dict)]
    if parts:
        for p in parts:
            out.append({"label": p.get("siteName") or f"Particle {p.get('particleIndex')}",
                        "decision": p.get("decision"), "predicted": _predicted(p, payload)})
        return out
    block = dict(payload)
    if workspace == "cri" and payload.get("historicParticle") and not payload.get("historicHeadline"):
        block.update({k: v for k, v in payload["historicParticle"].items() if k in ("isExternal",)})
    site = next((s.get("siteName") for s in payload.get("perSpectrum") or [] if isinstance(s, dict) and s.get("siteName")), "")
    out.append({"label": site or "Particle 1", "decision": payload.get("decision"), "predicted": _predicted(block, payload)})
    return out


def _report_particles(filename: str, data: bytes):
    """({particle key: labels}, set of keys that have their own "Particle Details" table)."""
    import zipfile
    from xml.etree import ElementTree as ET

    from services.eds.crin_report_parser import W, parse_report, particle_detail_tables
    from services.eds.doc_binary import doc_to_docx

    from services.eds.report_writer import read_detail_table

    raw = doc_to_docx(data) if filename.lower().endswith(".doc") else data
    rep = parse_report(io.BytesIO(raw))
    body = ET.fromstring(zipfile.ZipFile(io.BytesIO(raw)).read("word/document.xml")).find(W + "body")
    tables = particle_detail_tables(body)
    labels = {p["index"]: {} for p in rep["particles"]}
    for key, tbl in tables.items():  # read with the writer's label rules (indirect vs injector)
        labels[key] = read_detail_table(tbl)
    return labels, set(tables)


def build_form(workspace: str, payload: Dict[str, Any], filename: str, data: bytes) -> Dict[str, Any]:
    report, with_table = _report_particles(filename, data)
    predicted = _predicted_particles(workspace, payload)
    keys = []
    for pp in predicted:  # "Particle N" = analyst site N (services/eds/report_sites.py)
        m = _SITE.match(pp["label"] or "")
        keys.append(int(m.group(1)) if m and int(m.group(1)) in report else None)
    free = [k for k in sorted(report) if k not in keys]
    missing = [i for i, k in enumerate(keys) if k is None]
    if missing and len(missing) == len(free):
        # spectra grouped by page ("Particle #1"...) and as many groups as report particles: same order
        for i, k in zip(missing, free):
            keys[i] = k
    used = set(keys)
    particles = []
    for pp, key in zip(predicted, keys):
        label = f"Particle {key}" if key is not None else pp["label"]
        particles.append(_entry(key, label, pp["decision"], pp["predicted"], report.get(key, {}), key in with_table))
    for key, labels in sorted(report.items()):  # report particles without spectra / prediction
        if key not in used and key in with_table and any(_filled(v) for v in labels.values()):
            particles.append(_entry(key, f"Particle {key}", None, {}, labels, True))
    def _order(p):  # Particle 1, 2, ... by key, else by the number in the label
        m = re.search(r"(\d+)", p["label"] or "")
        return (p["key"] if p["key"] is not None else (int(m.group(1)) if m else 10 ** 6))
    particles.sort(key=_order)
    return {"workspace": workspace, "filename": filename, "particles": particles, "options": options(workspace)}


def _norm(value) -> str:
    items = value if isinstance(value, (list, tuple)) else [value]
    return "|".join(re.sub(r"\s+", " ", str(v or "")).strip().lower() for v in items if str(v or "").strip())


def _entry(key, label, decision, predicted, report, in_table) -> Dict[str, Any]:
    fields = {}
    for f in FIELD_KEYS:
        rep = (report.get(f) or "").strip()
        pred = predicted.get(f, [] if f in LIST_FIELDS else "")
        # exact cell text; a placeholder such as "??" or "--" is kept so that cancelling a change
        # leaves the cell as it was
        original = (_split(rep) if rep else []) if f in LIST_FIELDS else rep
        has_pred = bool(pred)
        changed = has_pred and _norm(pred) != _norm(original)
        value = list(pred) if (has_pred and f in LIST_FIELDS) else (pred if has_pred else original)
        origin = "prediction" if changed else ("report" if _norm(original) else "empty")
        fields[f] = {"value": value, "predicted": pred, "report": rep, "original": original,
                     "changed": changed, "origin": origin}
    return {"key": key if in_table else None, "label": label, "decision": decision, "inReportTable": bool(in_table),
            "fields": fields}


@lru_cache(maxsize=2)
def _options(workspace: str):
    from rule_engine.external_sources import SOURCES

    if workspace == "crin":
        import json
        from pathlib import Path
        from crin_engine.particle import CLASS_INFO
        kb = json.loads((Path(__file__).resolve().parents[2] / "crin_engine" / "knowledge" / "injector_components.json")
                        .read_text(encoding="utf-8"))
        comps = sorted({c.get("display_name", k) for k, c in kb.get("components", kb).items()})
        fams = sorted({f"{v['label']} ({v['grade']})" for v in CLASS_INFO.values()})
    else:
        from rule_engine import historic_particle as HP
        comps = sorted(set(HP.component_names().values()) - {HP.NO_SOURCE_NAME})
        fams = sorted({HP.class_label(f) for f in list(HP._materials().get("families", {})) + ["CRMN"]})
    from services.rules.labels import apply_labels
    return apply_labels(workspace, {"components": comps, "families": fams, "externalSources": sorted(SOURCES.values())})


def options(workspace: str) -> Dict[str, List[str]]:
    o = _options(workspace)
    return {k: list(v) for k, v in o.items()}
