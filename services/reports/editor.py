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

The two list fields (injector source, external source) also carry ``candidates``: every predicted
name the Results page lists (up to CANDIDATE_LIMIT, best first, with its score). Injector-source
candidates and their % are those of the particle's first spectrum in the Results page
"Probable Direct Injector Component" card. The SELECTED best ones are the prediction; the user
can tick any other candidate to add it.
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


CANDIDATE_LIMIT = 6  # list fields offer up to this many predicted names to pick from
SELECTED = 3         # the most compatible ones that start selected (written to the report)


def _component_candidates(cands, limit=CANDIDATE_LIMIT) -> List[Dict[str, Any]]:
    """[{name, pct, kind}] of the predicted injector components, best first.

    ``pct`` is the number the Results page shows for the candidate: its match score
    (``compatibilityPct``, ``confidence`` or ``compatibility`` x 100, kind "match"), else its share
    of the historic analyst reports (kind "share", as the Particle panel shows it), else None.
    Candidates without any support (share and compatibility 0) are left out.
    """
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    out, seen = [], set()
    for c in cands or []:
        if not isinstance(c, dict):
            continue
        n = c.get("name") or c.get("display_name")
        if not n or n in seen:
            continue
        if c.get("share") == 0.0 and c.get("compatibility", 0) in (0, 0.0, None):
            continue
        pct, kind = None, None
        if num(c.get("compatibilityPct")):
            pct, kind = c["compatibilityPct"], "match"
        elif num(c.get("confidence")):
            pct, kind = c["confidence"], "match"
        elif num(c.get("compatibility")):
            pct, kind = 100 * c["compatibility"], "match"
        elif num(c.get("share")):
            pct, kind = 100 * c["share"], "share"
        seen.add(n)
        out.append({"name": n, "pct": None if pct is None else round(pct), "kind": kind})
        if len(out) >= limit:
            break
    return out


def _external_candidates(sources, limit=CANDIDATE_LIMIT) -> List[Dict[str, Any]]:
    """[{name, pct}] of the probable external sources, as on the Results page: sources whose share
    rounds to 0% are left out (``pct`` is None when the source has no share)."""
    out, seen = [], set()
    for s in sources or []:
        if not isinstance(s, dict) or not s.get("name") or s["name"] in seen:
            continue
        share = s.get("share")
        pct = round(100 * share) if isinstance(share, (int, float)) else None
        if pct is not None and pct < 1:
            continue
        seen.add(s["name"])
        out.append({"name": s["name"], "pct": pct, "kind": None if pct is None else "share"})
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
    """Predicted value of every field. List fields hold the SELECTED best names; all candidates
    (up to CANDIDATE_LIMIT, with their score) are under the ``_candidates`` key."""
    ext = _external_candidates((block.get("externalSourcePrediction") or {}).get("sources"))
    ind = ((payload.get("indirectSourcePrediction") or {}).get("topIndirectSource") or {}).get("partName") or ""
    external_material = bool(block.get("isExternal"))
    comps = [] if external_material else _component_candidates(block.get("candidateComponents"))
    return {
        "chemistry": _chemistry(block),
        "surface_coating": "",
        "injector_source": ["Nil"] if external_material else [c["name"] for c in comps[:SELECTED]],
        "indirect_source": ind,
        "pump_source": "",
        "external_source": [s["name"] for s in ext[:SELECTED]],
        "remarks": "",
        "_candidates": {"injector_source": comps, "external_source": ext},
    }


def _spectrum_candidates(payload: Dict[str, Any], indices=None) -> Optional[List[Dict[str, Any]]]:
    """candidateComponents of the first spectrum (1-based ``indices``, default all spectra) that has
    any: the list the Results page shows in its "Probable Direct Injector Component" card, so the
    report offers the same components in the same order with the same Match %. None when no
    spectrum has candidates."""
    spectra = [s for s in payload.get("perSpectrum") or []]
    order = indices if indices else range(1, len(spectra) + 1)
    for i in order:
        sp = spectra[i - 1] if isinstance(i, int) and 1 <= i <= len(spectra) else None
        if isinstance(sp, dict) and sp.get("candidateComponents"):
            return sp["candidateComponents"]
    return None


def _with_spectrum_candidates(block: Dict[str, Any], payload: Dict[str, Any], indices=None) -> Dict[str, Any]:
    cands = _spectrum_candidates(payload, indices)
    return {**block, "candidateComponents": cands} if cands else block


def _predicted_particles(workspace: str, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    """[(site label, predicted fields, decision)] from an /api/analyze or /api/crin/analyze result.

    Injector-source candidates come from the particle's spectra (see _spectrum_candidates), not from
    the particle model's share ranking, so their % equals the Results page Match column."""
    out = []
    parts = [p for p in (payload.get("particles") or []) if isinstance(p, dict)]
    if parts:
        for p in parts:
            block = _with_spectrum_candidates(p, payload, p.get("spectrumIndices"))
            out.append({"label": p.get("siteName") or f"Particle {p.get('particleIndex')}",
                        "decision": p.get("decision"), "predicted": _predicted(block, payload)})
        return out
    block = _with_spectrum_candidates(dict(payload), payload)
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
    candidates = predicted.get("_candidates") or {}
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
        if f in LIST_FIELDS:
            fields[f]["candidates"] = list(candidates.get(f) or [])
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
