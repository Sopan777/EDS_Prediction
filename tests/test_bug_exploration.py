"""
tests/test_bug_exploration.py
=============================
Property 1 (Bug Condition) exploration tests for the
"eds-prediction-accuracy-and-rules-fix" spec.

Each test encodes the EXPECTED behaviour from design.md (`expectedBehavior`)
for one bug-condition kind. On the unfixed code these tests FAIL; the failure
is the counterexample that proves the defect exists. After the fix they must
pass unchanged (tasks 3.4, 4.8, 5.6, 6.10, 7.8, 8.9, 9.5 and 11.1).

Counterexamples observed on the unfixed code are recorded in
docs/exploration_findings.md.
"""
from __future__ import annotations

import csv
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

HISTORIC = ROOT / "data" / "historic"
WEAK_CRI_COMPONENTS = ("CRI_INJECTOR_BODY", "ARMATURE_PLATE", "ARMATURE_GUIDE", "VFK_SHIM")
WORKBOOK_SHEETS = [
    "Summary", "Particles", "Family_Metrics", "Component_Metrics",
    "Rule_Validation", "Confusion", "Excluded_Flagged",
]


def _require_test_db():
    """Django-DB tests must never run against the production databases.

    Without pytest-django there are no migrated test databases, so seeding
    rows would write to spectral_lab.db / crin_lab.db. That is the TEST_RUN
    defect itself, so the test fails here instead of touching production data.
    """
    try:
        import pytest_django  # noqa: F401
    except ImportError:
        pytest.fail("pytest-django is not installed: no migrated test databases (TEST_RUN defect 1.15)")
    import django
    django.setup()
    from django.conf import settings
    for alias in ("default", "crin"):
        name = str(settings.DATABASES[alias]["NAME"])
        assert "test" in Path(name).name or name.startswith("file:memorydb") or name == ":memory:", (
            f"database alias {alias!r} points at {name}, not a test database"
        )


# ---------------------------------------------------------------------------
# CRI_VALIDATION (1.1, 1.4)
# ---------------------------------------------------------------------------
def test_cri_validation_report_is_complaint_grouped():
    path = HISTORIC / "cri_validation.json"
    assert path.exists(), "no CRI grouped validation report (data/historic/cri_validation.json)"
    rep = json.loads(path.read_text(encoding="utf-8"))
    assert rep.get("split") == "complaint_grouped"
    metrics = rep.get("baseline") or {}
    for key in ("family_acc", "comp_hit@1", "comp_hit@3", "per_component_recall"):
        assert key in metrics, f"baseline block lacks {key}"
    missing = (rep.get("missing_inputs") or {}).get("raw_reports") or []
    if missing:
        assert rep.get("status") == "partial", "raw reports are missing but status is not 'partial'"
    else:
        assert rep.get("status") in ("complete", "partial")


# ---------------------------------------------------------------------------
# CRI_PARTICLE (1.2)
# ---------------------------------------------------------------------------
def test_cri_weak_components_beat_grouped_baseline():
    """Confirmed target (task 5.5, docs/cri_engine_comparison.md): the CRI default
    is the historic model with rule fallback; for each weak component the best selectable engine must
    beat the grouped rule_engine hit@3 baseline, or the component is
    "insufficient data (n=...)". The 95 % overall figure is not required."""
    from services.rules.ruleset import SHIPPED_ENGINE

    assert SHIPPED_ENGINE["cri"] == "historic_model"  # switched after the full CRI data set (docs/cri_engine_comparison.md)
    path = HISTORIC / "cri_validation.json"
    assert path.exists(), "no CRI grouped validation report"
    rep = json.loads(path.read_text(encoding="utf-8"))
    comparison = rep.get("comparison") or {}
    assert "rule_engine" in comparison and len(comparison) > 1, "no engine comparison (B.3)"
    base = comparison["rule_engine"]["per_component_recall"]
    alternatives = [v["per_component_recall"] for k, v in comparison.items() if k != "rule_engine"]
    for comp in WEAK_CRI_COMPONENTS:
        entries = [a.get(comp) for a in alternatives]
        # A weak component absent from the report has no labelled particles with spectra.
        if all(e is None or isinstance(e, str) for e in entries):
            assert all(e is None or e.startswith("insufficient data (n=") for e in entries), (comp, entries)
            continue
        b = base.get(comp)
        b_hit3 = b["hit@3"] if isinstance(b, dict) else 0.0
        best = max(e["hit@3"] for e in entries if isinstance(e, dict))
        assert best > b_hit3, f"{comp}: best engine hit@3 {best} not above baseline {b_hit3}"

# ---------------------------------------------------------------------------
# CRI_SOURCE_ROW (1.3)
# ---------------------------------------------------------------------------
def test_cri_source_row_column_shift_is_repaired():
    from training.cri_row_cleaner import clean_spectrum

    row = {"In": 2.27, "C": 1.22, "O": 1.16, "Mn": 95.36, "Fe": 100.0}
    clean, outcome, reasons = clean_spectrum(row)
    assert outcome == "repaired:column_shift", (outcome, reasons)
    assert reasons and all(reasons)
    assert "In" not in clean
    assert clean == pytest.approx({"C": 2.27, "O": 1.22, "Mn": 1.16, "Fe": 95.36})


def test_cri_source_row_garbage_and_zero_get_reasoned_outcomes():
    from training.cri_row_cleaner import clean_spectrum, clean_text_field

    text, outcome, reasons = clean_text_field("probable_injector_source", "[pic] [pic]")
    assert outcome.startswith("repaired:garbage_field:"), outcome
    assert text == "" and reasons

    _, outcome, reasons = clean_spectrum({"C": 0.0, "Fe": 0.0})
    assert outcome == "excluded:zero_spectrum" and reasons


# ---------------------------------------------------------------------------
# RULE_EDIT (1.5 - 1.7)
# ---------------------------------------------------------------------------
def test_rule_set_disabling_a_family_changes_cri_prediction():
    _require_test_db()
    from services.prediction.engine import run_prediction
    from services.rules.ruleset import effective_from_overrides

    rules = effective_from_overrides("cri", {"families": {"F1a": {"enabled": False}}})
    plain_carbon = {"Fe": 98.6, "Mn": 0.6, "Si": 0.3, "C": 0.5}
    res = run_prediction(composition=plain_carbon, ruleset=rules)
    assert res.get("familyCode") != "F1a"
    assert all(f.get("family_id") != "F1a" for f in res.get("allFamiliesScored", []))
    assert all(sp.get("familyCode") != "F1a" for sp in res.get("perSpectrum", []))
    assert isinstance(res.get("ruleSet"), dict) and "version" in res["ruleSet"]
    assert isinstance(res.get("predictionEngine"), dict) and res["predictionEngine"].get("id")


def test_rule_set_min_greater_than_max_is_rejected_with_field_path():
    from apps.rules.schema import validate_overrides

    payload = {"families": {"CRIN-F4": {"element_bands": {"Cr": {"min": 2.2, "max": 0.6}}}}}
    errors = validate_overrides("crin", payload)
    assert any(
        e["field"] == "families.CRIN-F4.element_bands.Cr" and e["code"] == "min_gt_max" for e in errors
    ), errors


# ---------------------------------------------------------------------------
# PAGE_LOAD (1.9) - the server-side parts; the storage and render parts are
# in tests/js/bug_exploration.test.mjs
# ---------------------------------------------------------------------------
def test_crin_results_page_repredicts_against_crin_endpoint():
    src = (ROOT / "static" / "js" / "results.js").read_text(encoding="utf-8")
    assert "fetch('/api/analyze'" not in src, "repredictAllSpectra posts to a hard-coded /api/analyze"
    tpl = (ROOT / "templates" / "crin" / "results.html").read_text(encoding="utf-8")
    assert "ANALYZE_API_URL" in tpl and "api_crin_analyze" in tpl, "CRIN results page sets no CRIN analyze URL"


def test_legacy_crin_history_row_is_listed():
    _require_test_db()
    from django.test import Client
    from apps.crin.models import CRINAnalysisHistory

    CRINAnalysisHistory.objects.using("crin").create(
        id="crin-legacy-explore-1",
        timestamp="2024-01-01 10:00:00",
        source_type="manual",
        filename="legacy.docx",
        particle_location="Z Hole",
        decision="IDENTIFIED",
        primary_component="Magnet Sleeve",
        composition_json=json.dumps({"Fe": 96.5, "Cr": 1.1, "Mn": 1.2, "Si": 0.3}),
        full_result_json=None,
    )
    resp = Client().get("/crin/history/")
    assert resp.status_code == 200
    payloads = json.loads(resp.context["history_payloads_json"])
    assert any(p.get("analysisId") == "crin-legacy-explore-1" for p in payloads), (
        "legacy CRIN history row without full_result_json is missing from the history payloads"
    )


# ---------------------------------------------------------------------------
# FAMILY_RULE (1.10 - 1.12)
# ---------------------------------------------------------------------------
def _crin_historic():
    sys.path.insert(0, str(ROOT / "training"))
    from evaluate_crin_historic import load
    return load()


def test_crin_rule_engine_ranks_injector_body_for_cr_mn_particles():
    from crin_engine.scoring import predict_crin_spectrum

    sites, spectra = _crin_historic()
    n = top3 = 0
    for key, site in sites.items():
        comps = [c for c in site["components"].split("|") if c]
        if comps[:1] != ["INJECTOR_BODY"] or site["family_code"] != "CRIN-F4":
            continue
        for sp in spectra.get(key, []):
            pred = predict_crin_spectrum(sp["values"], location_hint=site["location"])
            if pred.get("familyCode") != "CRIN-F4":
                continue
            n += 1
            ids = [c["component_id"] for c in pred.get("candidates", [])][:3]
            top3 += "INJECTOR_BODY" in ids
    assert n > 0, "no Cr-Mn INJECTOR_BODY particles found in the CRIN historic set"
    assert top3 / n >= 0.5, (
        f"INJECTOR_BODY is in the top 3 for only {top3}/{n} Cr-Mn spectra where analysts list it first"
    )


def test_crin_rule_validation_covers_every_family_and_component():
    path = HISTORIC / "rule_validation_crin.json"
    assert path.exists(), "no CRIN rule validation report"
    rep = json.loads(path.read_text(encoding="utf-8"))
    fams = json.loads((ROOT / "crin_engine" / "knowledge" / "material_families.json").read_text(encoding="utf-8"))["families"]
    fam_rows = {r["family"] for r in rep["families"]}
    pair_rows = {(r["family"], r["component"]) for r in rep["components"]}
    for fid, fdef in fams.items():
        assert fid in fam_rows, f"family {fid} has no validation row"
        for cid in fdef.get("components", []) + fdef.get("low_prior_components", []):
            assert (fid, cid) in pair_rows, f"{fid} x {cid} has no validation row"
    for row in rep["families"]:
        for key in ("support", "precision", "recall", "hit_rate", "action", "evidence"):
            assert key in row, f"family row {row.get('family')} lacks {key}"


# ---------------------------------------------------------------------------
# LABELLED_ROW (1.13)
# ---------------------------------------------------------------------------
def _hss_valve_piece_rows():
    path = ROOT / "data" / "primary" / "CRIN_Spectra_Consolidation.csv"
    assert path.exists(), "data/primary/CRIN_Spectra_Consolidation.csv is not on disk"
    out = []
    non_metal = {"C", "O", "N", "F", "Cl", "Br", "Na", "K", "Ca", "Mg", "Rb"}
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if (row.get("ComponentName") or "").strip().lower() != "valve piece":
                continue
            vals = {}
            for k, v in row.items():
                if k and len(k) <= 2 and k[0].isupper() and k not in non_metal:
                    try:
                        vals[k] = float(v)
                    except (TypeError, ValueError):
                        pass
            total = sum(v for v in vals.values() if v > 0)
            if total <= 0:
                continue
            w = 100 * max(vals.get("W", 0.0), 0) / total
            mo = 100 * max(vals.get("Mo", 0.0), 0) / total
            if w >= 3 and mo >= 3:
                out.append(f"CRIN_Spectra_Consolidation.csv:{row['Sr No']}")
    return out


def test_hss_valve_piece_rows_are_flagged():
    rows = _hss_valve_piece_rows()
    assert rows, "expected Valve piece rows with HSS-level W and Mo"
    path = HISTORIC / "rule_validation_crin.json"
    assert path.exists(), "no CRIN rule validation report, so no flagged-row list"
    rep = json.loads(path.read_text(encoding="utf-8"))
    flagged = {r["row_ref"] for r in rep.get("flagged_rows", [])}
    missing = [r for r in rows if r not in flagged]
    assert not missing, f"{len(missing)} HSS 'Valve piece' rows are not flagged, e.g. {missing[:3]}"


# ---------------------------------------------------------------------------
# BATCH_RUN (1.14)
# ---------------------------------------------------------------------------
def test_historic_batch_workbook_exists_with_required_sheets():
    path = ROOT / "outputs" / "historic_batch_latest.xlsx"
    assert path.exists(), "no historic batch workbook (outputs/historic_batch_latest.xlsx)"
    from openpyxl import load_workbook

    wb = load_workbook(path, read_only=True)
    assert wb.sheetnames == WORKBOOK_SHEETS
    ws = wb["Particles"]
    header = [c for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True))]
    src_col = header.index("source_file")
    for row in ws.iter_rows(min_row=2, values_only=True):
        assert "FTIR" not in str(row[src_col] or "").upper()


# ---------------------------------------------------------------------------
# TEST_RUN (1.15)
# ---------------------------------------------------------------------------
def test_test_databases_are_migrated_per_workspace():
    ini = ROOT / "pytest.ini"
    assert ini.exists(), "no pytest.ini: DJANGO_SETTINGS_MODULE and markers are not configured"
    assert "DJANGO_SETTINGS_MODULE" in ini.read_text(encoding="utf-8")
    import pytest_django  # noqa: F401  (ImportError is the counterexample)
    import django
    django.setup()
    from django.conf import settings
    for alias in ("default", "crin"):
        assert settings.DATABASES[alias].get("TEST", {}).get("NAME"), f"{alias} has no file-based TEST.NAME"
    import database
    assert hasattr(database, "_db_path"), "database.py still hard-codes the production DB path"

