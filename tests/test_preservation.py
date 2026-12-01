"""
tests/test_preservation.py
==========================
Release checks: behaviour that every change must preserve.

- CRIN cross-validation stays at or above the recorded floor;
- API responses keep every field of the recorded contract;
- no result reports certainty, abstention is kept;
- only EDS reports reach the historic datasets;
- pinned rule-engine predictions equal the recorded snapshots;
- report extraction and the database tables are unchanged.

The reference behaviour is recorded by tests/tools/capture_baseline.py in
tests/data/baseline_snapshots/; re-record it only for a reviewed change.
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings, strategies as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from tests.tools.baseline_common import (  # noqa: E402
    CRIN_ARTIFACTS, FIXED_INPUTS, KNOWLEDGE_FILES, SNAP, UNMANAGED_TABLES,
    cri_prediction_summary, crin_particle_summary, load_json, seeded_compositions, sha256, type_map,
)

pytestmark = pytest.mark.skipif(not SNAP.exists(), reason="baseline snapshots not captured")

#: 3.5 exemption (approved by the user with the CRI data in Downloads\DATA): the CRI default engine is now the
#: historic particle model with rule-engine fallback. The snapshot is of the rule engine, so those tests pin it.
PINNED = {"engine": "rule_engine"}
CRIN_FLOOR = {"family_acc": 0.896, "comp_hit@1": 0.8696, "comp_hit@3": 0.9231, "comp_first@1": 0.8395}
CERTAINTY_KEYS = {"confidence", "compatibility", "probability", "share"}
METAL_FAMILY_FREE = {"UNKNOWN", "CRIN-F10", "EXTERNAL", None, ""}


def certainty_violations(obj, path="$"):
    """Fields that claim certainty.

    ``confidence`` / ``compatibility`` / ``probability`` / ``share`` are
    fractions in some payload parts and percentages in others (the CRI
    candidate ``confidence`` is ``round(compatibility * 100)``; that contract
    is preserved by 3.2). A value in [0, 1] must stay below 1.0; a value above
    1 is read as a percentage and must stay below 100. Percent fields of the
    same quantities (``compatibilityPct``, ``confidencePct``,
    ``family_compatibility_pct`` ...) must stay below 100. Composition
    percentages such as ``alloyTotalPct`` are measurements, not confidence,
    and are not checked.
    """
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                low = k.lower()
                # ints are percentages (round(x * 100)); a float 1.0 is a certain fraction
                if k in CERTAINTY_KEYS and ((isinstance(v, float) and v == 1.0) or v >= 100):
                    out.append((p, v))
                elif low.endswith("pct") and any(w in low for w in ("confid", "compatib", "probab", "share")) and v >= 100:
                    out.append((p, v))
            else:
                out.extend(certainty_violations(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(certainty_violations(v, f"{path}[{i}]"))
    return out


# ---------------------------------------------------------------------------
# CRIN CV floor
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_crin_cv_floor_with_defaults():
    from training.build_crin_historic_model import cross_validate
    from training.evaluate_crin_historic import load

    sites, spectra = load()
    cv = cross_validate(sites, spectra, 5)
    for k, floor in CRIN_FLOOR.items():
        assert cv[k] >= floor, f"CRIN CV {k} = {cv[k]} below the floor {floor}"
    snap = load_json("crin_cv.json")
    for k in CRIN_FLOOR:
        assert cv[k] == pytest.approx(snap[k], abs=1e-9), f"CRIN CV {k} changed: {snap[k]} -> {cv[k]}"


# ---------------------------------------------------------------------------
# API contract superset
# ---------------------------------------------------------------------------
# The API contract was recorded with one user-calibrated ratio gate in the database
# (it appears under ``topFamily.ratioGates``); the test inserts the same row so the
# check does not depend on the local installation.
CONTRACT_RATIO_GATES = [
    ("gate-f4-test", "F4", "Cr / Ni", "Cr", "Ni", 1.85, 2.3, "Test gate", 1, "2026-11-20 13:37:11", "Dr. Marcus Vance"),
]


def _copy_ratio_gates_from_production():
    import database

    rows = CONTRACT_RATIO_GATES
    dst = database.get_connection()
    try:
        dst.executemany("INSERT OR REPLACE INTO ratio_gates VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [tuple(r) for r in rows])
        dst.commit()
    finally:
        dst.close()


@pytest.mark.django_db(databases=["default", "crin"], transaction=True)
def test_api_responses_are_supersets_of_the_contract():
    from django.test import Client

    snap = load_json("api_contract.json")
    _copy_ratio_gates_from_production()
    c = Client()
    for name, inp in FIXED_INPUTS.items():
        calls = {
            "/api/analyze": ({"spectra": inp["spectra"], **({"location": inp["location"]} if inp.get("location") else {})}),
            "/api/predict-spectrum": {"spectrum": inp["spectra"][0], "spectrum_index": 1},
            "/api/crin/analyze": {"spectra": inp["spectra"], "particle_location": inp.get("location")},
            "/api/crin/predict-spectrum": {"spectrum": inp["spectra"][0], "spectrumIndex": 1, "location": inp.get("location")},
        }
        for url, body in calls.items():
            r = c.post(url, data=json.dumps(body), content_type="application/json")
            ref = snap[url][name]
            assert r.status_code == ref["status"], (url, name, r.status_code)
            got = type_map(r.json())
            for p, types in ref["types"].items():
                if ".elementDistances." in p:
                    # keys under elementDistances are element symbols (data, not schema); a historic
                    # candidate has no fingerprint distances. The dict itself is still required.
                    assert p.split(".elementDistances.")[0] + ".elementDistances" in got, p
                    continue
                if p.endswith("Elements[]"):
                    # list items of matched/missing elements are data; an empty list is valid
                    assert p[:-2] in got and got[p[:-2]] == {"array"}, p
                    continue
                assert p in got, f"{url} [{name}] lost field {p}"
                # a nullable field may now carry a value (the CRI default engine answers where the
                # rule engine abstained); any other type change breaks the contract
                ok = set(types) == got[p] or (set(types) | got[p]) - {"null"} <= {"string"} \
                    or (set(types) | got[p]) - {"null"} <= {"number"}
                assert ok, f"{url} [{name}] {p}: {types} -> {sorted(got[p])}"
            if url.endswith("analyze") and "predictionModel" in json.dumps(ref["types"]):
                assert isinstance(r.json().get("predictionModel"), str)


# ---------------------------------------------------------------------------
# no certainty values, abstention kept
# ---------------------------------------------------------------------------
ELEMENTS = ["Fe", "C", "O", "Mn", "Si", "Cr", "Ni", "Mo", "Cu", "Sn", "Zn", "P", "S", "Al", "W", "V", "F"]
compositions = st.one_of(
    st.just({}),
    st.dictionaries(st.sampled_from(ELEMENTS), st.floats(min_value=-5, max_value=150, allow_nan=False), min_size=1, max_size=1),
    st.dictionaries(st.sampled_from(ELEMENTS), st.floats(min_value=-5, max_value=120, allow_nan=False), min_size=2, max_size=8),
)


def _crin_spectrum_full(comp):
    from services.crin.engine import predict_single_crin_spectrum_full
    return predict_single_crin_spectrum_full(spec=comp, spec_index=1, meta={}, location_hint=None)


def _cri_spectrum_full(comp):
    from rule_engine.scoring import get_knowledge_base
    from services.prediction.engine import predict_single_spectrum_full
    return predict_single_spectrum_full(spec=comp, spec_index=1, spec_meta=None,
                                        fallback_elements=list(comp), kb=get_knowledge_base())


def _django():
    import django
    django.setup()


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(compositions)
def test_crin_particle_model_has_no_certainty_values(comp):
    from crin_engine.particle import predict_crin_particle

    res = predict_crin_particle([comp] if comp else [])
    assert not certainty_violations(res), certainty_violations(res)


@settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(compositions)
def test_no_certainty_values_for_random_compositions(comp):
    _django()
    clean = {k: v for k, v in comp.items() if v > 0}
    if clean:
        for fn in (_crin_spectrum_full, _cri_spectrum_full):
            try:
                out = fn(clean)
            except (ValueError, ZeroDivisionError):
                continue
            assert not certainty_violations(out), (fn.__name__, certainty_violations(out))


def test_non_metallic_inputs_abstain():
    _django()
    from crin_engine.particle import predict_crin_particle

    for comp in ({"C": 60.0, "O": 30.0, "F": 10.0}, {"C": 70.0, "O": 25.0, "Si": 5.0}):
        cri = _cri_spectrum_full(comp)
        assert cri["decision"] in ("unknown", "insufficient_data", "ambiguous"), cri["decision"]
        assert cri["familyCode"] == "NONE" or cri["decision"] != "identified"
        crin = predict_crin_particle([comp])
        assert crin["family_code"] in METAL_FAMILY_FREE or crin.get("is_external"), crin["family_code"]


@pytest.mark.django_db(databases=["default", "crin"], transaction=True)
def test_service_payloads_have_no_certainty_values():
    from services.crin.engine import run_crin_prediction
    from services.prediction.engine import run_prediction

    for inp in FIXED_INPUTS.values():
        assert not certainty_violations(run_prediction(spectra=inp["spectra"]))
        assert not certainty_violations(run_crin_prediction(spectra=inp["spectra"]))


# ---------------------------------------------------------------------------
# only EDS reports
# ---------------------------------------------------------------------------
@settings(max_examples=80, deadline=None)
@given(st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=20),
       st.sampled_from(["FTIR", "ftir", "FT-IR", "FTIR ANALYSIS REPORT"]),
       st.text(alphabet=st.characters(min_codepoint=32, max_codepoint=126), max_size=20),
       st.sampled_from(["source_file", "header", "chemistry"]))
def test_non_eds_report_markers_are_always_excluded(prefix, marker, suffix, field):
    from training.cri_row_cleaner import clean_row, is_non_eds_report

    text = f"{prefix} {marker} {suffix}"
    assert is_non_eds_report(text)
    row = {"source_file": "CRI/report.doc", field: text}
    clean, outcome, reasons = clean_row(row, [{"Fe": 98.0, "Mn": 1.0, "Si": 1.0}])
    assert clean is None and outcome == "excluded:non_eds_report" and reasons


def test_no_non_eds_reports_in_historic_datasets():
    import csv

    for name in ("crin_sites.csv", "cri_sites.csv"):
        path = ROOT / "data" / "historic" / name
        if not path.exists():
            continue
        for r in csv.DictReader(open(path, encoding="utf-8")):
            assert "FTIR" not in (r.get("file") or "").upper(), r["file"]


# ---------------------------------------------------------------------------
# default predictions equal the snapshot
# ---------------------------------------------------------------------------
def test_crin_default_particle_predictions_equal_snapshot():
    import csv
    from collections import defaultdict
    from crin_engine.particle import predict_crin_particle

    snap = load_json("crin_particle_predictions.json")
    sites = {r["site_key"]: r for r in csv.DictReader(open(ROOT / "data/historic/crin_sites.csv", encoding="utf-8"))}
    spectra = defaultdict(list)
    for line in open(ROOT / "data/historic/crin_spectra.jsonl", encoding="utf-8"):
        r = json.loads(line)
        spectra[r["site_key"]].append(r["values"])
    assert len(spectra) == len(snap["historic"])
    diffs = []
    for key, sp in spectra.items():
        got = crin_particle_summary(predict_crin_particle(sp, location_hint=sites.get(key, {}).get("location")))
        if got != snap["historic"][key]:
            diffs.append((key, snap["historic"][key], got))
    for i, comp in enumerate(seeded_compositions()):
        got = crin_particle_summary(predict_crin_particle([comp]))
        if got != snap["seeded"][str(i)]:
            diffs.append((f"seeded:{i}", snap["seeded"][str(i)], got))
    assert not diffs, f"{len(diffs)} CRIN default predictions changed, e.g. {diffs[:2]}"


@pytest.mark.django_db(databases=["default", "crin"], transaction=True)
def test_cri_default_predictions_equal_snapshot_fixed_and_seeded():
    from services.prediction.engine import run_prediction

    snap = load_json("cri_predictions.json")
    diffs = []
    for name, inp in FIXED_INPUTS.items():
        got = cri_prediction_summary(run_prediction(spectra=inp["spectra"], location=inp.get("location"), ruleset=PINNED))
        if got != snap["fixed"][name]:
            diffs.append((name, snap["fixed"][name], got))
    for i, comp in enumerate(seeded_compositions()):
        got = cri_prediction_summary(run_prediction(spectra=[comp], ruleset=PINNED))
        if got != snap["seeded"][str(i)]:
            diffs.append((f"seeded:{i}", snap["seeded"][str(i)], got))
    assert not diffs, f"{len(diffs)} CRI default predictions changed, e.g. {diffs[:2]}"


@pytest.mark.slow
@pytest.mark.django_db(databases=["default", "crin"], transaction=True)
def test_cri_default_predictions_equal_snapshot_historic():
    from collections import defaultdict
    from services.prediction.engine import run_prediction

    snap = load_json("cri_predictions.json")["historic"]
    groups = defaultdict(list)
    for line in open(ROOT / "data/historic/cri_spectra.jsonl", encoding="utf-8"):
        r = json.loads(line)
        groups[r["site_key"]].append(r["values"])
    diffs = []
    for key, sp in groups.items():
        if key not in snap:
            continue
        got = cri_prediction_summary(run_prediction(spectra=sp, ruleset=PINNED))
        if got != snap[key]:
            diffs.append((key, snap[key], got))
    assert not diffs, f"{len(diffs)} CRI historic predictions changed, e.g. {diffs[:2]}"


# ---------------------------------------------------------------------------
# 3.6: extraction unchanged
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_extraction_output_equals_snapshot():
    from services.eds.extractor import extract_all_spectra_from_file

    snap = load_json("extraction.json")
    for name, ref in snap.items():
        path = ROOT / "data" / "reports" / name
        try:
            spectra, elements, meta = extract_all_spectra_from_file(path)
            got = {"spectra": spectra, "analysed_elements": elements, "spectra_count": len(spectra),
                   "metadata_keys": sorted(meta.keys())}
        except Exception as e:
            got = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        assert got == json.loads(json.dumps(ref)), f"extraction of {name} changed"


# ---------------------------------------------------------------------------
# 3.7: stored rows and table columns unchanged
# ---------------------------------------------------------------------------
def test_stored_tables_keep_columns_and_rows():
    """Columns must be identical; rows may only grow.

    The snapshot is of the production files of the installation it was recorded on.
    Normal use adds history and audit rows, so "unchanged" means: no column added or
    removed, and (on that installation) no stored row lost.
    """
    snap = load_json("tables.json")
    for db_name, info in snap.items():
        path = ROOT / db_name
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            present = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            # Row counts are only comparable on the installation the snapshot was taken from;
            # a new installation (fresh checkout, other PC) starts with the seeded rows only.
            hist_t = "analysis_history" if db_name == "spectral_lab.db" else "crin_analysis_history"
            hist = info["tables"].get(hist_t, {})
            same_install = (hist_t in present and hist.get("present")
                            and con.execute(f"SELECT COUNT(*) FROM {hist_t}").fetchone()[0] >= hist.get("rows", 0) > 0)
            for t, ref in info["tables"].items():
                if not ref["present"]:
                    continue
                assert t in present, f"{db_name}:{t} disappeared"
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
                assert cols == ref["columns"], f"{db_name}:{t} columns changed: {ref['columns']} -> {cols}"
                n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                if same_install:
                    assert n >= ref["rows"], f"{db_name}:{t} lost rows: {ref['rows']} -> {n}"
        finally:
            con.close()


# ---------------------------------------------------------------------------
# 3.8: previously passing tests keep passing
# ---------------------------------------------------------------------------
@pytest.mark.slow
def test_previously_passing_tests_still_pass():
    ref = load_json("passing_tests.json")
    ids = ref["passed"]
    assert len(ids) >= 177
    env = dict(os.environ, DHATU_TEST_DB_SUFFIX="_nested")
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *ids],
                       cwd=ROOT, capture_output=True, text=True, env=env)
    tail = "\n".join(r.stdout.splitlines()[-15:])
    assert r.returncode == 0, tail


# ---------------------------------------------------------------------------
# 3.9: CRIN baseline artifacts byte-identical
# ---------------------------------------------------------------------------
def test_crin_baseline_artifacts_are_byte_identical():
    snap = load_json("hashes.json")["crin_artifacts"]
    for p in CRIN_ARTIFACTS:
        assert sha256(ROOT / p) == snap[p], f"{p} changed"
