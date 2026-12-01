"""Rule-set overrides reach the engines in memory and are recorded (design C.4-C.6, Property 4)."""
import json
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from services.rules import ruleset as R
from tests.tools.baseline_common import KNOWLEDGE_FILES, sha256

ROOT = Path(__file__).resolve().parents[1]
PLAIN_CARBON = {"Fe": 98.6, "Mn": 0.6, "Si": 0.3, "C": 0.5}
CR_MN = {"Fe": 96.6, "Cr": 1.1, "Mn": 1.25, "Si": 0.3, "C": 0.75}


@pytest.fixture
def knowledge_hashes():
    before = {p: sha256(ROOT / p) for p in KNOWLEDGE_FILES}
    yield
    after = {p: sha256(ROOT / p) for p in KNOWLEDGE_FILES}
    assert before == after, "a knowledge file was modified"


def test_cri_disabled_family_never_reported(knowledge_hashes):
    from services.prediction.engine import run_prediction

    base = run_prediction(composition=PLAIN_CARBON, ruleset={"engine": "rule_engine"})
    assert base["familyCode"] == "F1a" and base["ruleSet"]["version"] is None
    rules = R.effective_from_overrides("cri", {"engine": "rule_engine", "families": {"F1a": {"enabled": False}}})
    res = run_prediction(composition=PLAIN_CARBON, ruleset=rules)
    assert res["familyCode"] != "F1a"
    assert all(f["family_id"] != "F1a" for f in res["allFamiliesScored"])
    assert res["ruleSet"]["checksum"] == rules.checksum and res["predictionEngine"]["id"] == "rule_engine"


def test_cri_band_override_changes_feasibility(knowledge_hashes):
    from services.prediction.engine import run_prediction

    # F1a allows Mn up to ~1.18 wt%; tighten it so this steel no longer fits F1a
    rules = R.effective_from_overrides("cri", {"engine": "rule_engine", "families": {"F1a": {"element_bands": {"Mn": {"min": 0.0, "max": 0.1}}}}})
    res = run_prediction(composition=PLAIN_CARBON, ruleset=rules)
    f1a = [f for f in res["allFamiliesScored"] if f["family_id"] == "F1a"]
    assert res["familyCode"] != "F1a" or (f1a and f1a[0]["compatibility"] == 0.0)


def test_cri_component_tiers_are_respected(knowledge_hashes):
    from services.prediction.engine import run_prediction

    rules = R.effective_from_overrides("cri", {"engine": "rule_engine", "families": {"F1a": {
        "components": ["CRI_INJECTOR_BODY", "MAGNET_CORE"], "low_prior_components": ["VFK_SHIM"]}}})
    res = run_prediction(composition=PLAIN_CARBON, ruleset=rules)
    ids = [c["component_id"] for c in res["candidateComponents"]]
    assert ids and set(ids) <= {"CRI_INJECTOR_BODY", "MAGNET_CORE", "VFK_SHIM"}
    if "VFK_SHIM" in ids:
        assert ids.index("VFK_SHIM") == len(ids) - 1


def test_cri_thresholds_move_the_decision(knowledge_hashes):
    from services.prediction.engine import run_prediction

    strict = R.effective_from_overrides("cri", {"engine": "rule_engine", "abstention": {"cri": {"min_compatibility": 0.99}}})
    res = run_prediction(composition=PLAIN_CARBON, ruleset=strict)
    assert res["decision"] == "unknown"


def test_cri_combined_engine_adds_historic_fields(knowledge_hashes):
    from services.prediction.engine import run_prediction

    rules = R.effective_from_overrides("cri", {"engine": "combined"})
    res = run_prediction(composition=PLAIN_CARBON, location="Z Hole", ruleset=rules)
    assert res["predictionEngine"]["id"] == "combined"
    assert "historicParticle" in res
    assert all("basis" in c for c in res["candidateComponents"])
    assert res["familyCode"] == "F1a"  # family decision stays the rule engine's


def test_crin_disabled_family_and_component_tiers(knowledge_hashes):
    from services.crin.engine import run_crin_prediction

    rules = R.effective_from_overrides("crin", {"families": {
        "CRIN-F4": {"components": ["INJECTOR_BODY", "MAGNET_CORE"], "low_prior_components": ["MAGNET_HOUSING"]},
        "CRIN-F6": {"enabled": False}}})
    res = run_crin_prediction(spectra=[CR_MN, CR_MN], case_info={"particle_location": "Z Hole"}, ruleset=rules)
    assert res["ruleSet"]["checksum"] == rules.checksum
    for p in res.get("particles", []):
        assert p["familyCode"] != "CRIN-F6"
        if p["familyCode"] == "CRIN-F4":
            ids = [c["component_id"] for c in p["candidateComponents"]]
            assert set(ids) <= {"INJECTOR_BODY", "MAGNET_CORE", "MAGNET_HOUSING"}
            if "MAGNET_HOUSING" in ids:
                assert ids[-1] == "MAGNET_HOUSING"
    for sp in res["perSpectrum"]:
        assert sp["familyCode"] != "CRIN-F6"


def test_crin_rule_engine_choice_keeps_spectrum_headline(knowledge_hashes):
    from services.crin.engine import run_crin_prediction

    rules = R.effective_from_overrides("crin", {"engine": "rule_engine"})
    res = run_crin_prediction(spectra=[CR_MN], ruleset=rules)
    assert res["predictionEngine"]["id"] == "rule_engine"
    assert res.get("predictionModel") != "historic_particle_model"


# ---------------------------------------------------------------------------
# Property 4 (random valid rule sets x compositions around family prototypes)
# ---------------------------------------------------------------------------
CRI_FAMS = ["F1a", "F1b", "F2", "F3", "F4"]
COMPS = [PLAIN_CARBON, {"Fe": 97.6, "Mn": 1.5, "Si": 0.3, "C": 0.6},
         {"Fe": 96.9, "Cr": 1.45, "Mn": 0.35, "Si": 0.25, "C": 1.0},
         {"Fe": 71.3, "Cr": 18.2, "Ni": 8.4, "Mn": 1.6, "Si": 0.5}]


@settings(max_examples=25, deadline=None)
@given(st.lists(st.sampled_from(CRI_FAMS), min_size=1, max_size=3, unique=True), st.sampled_from(COMPS),
       st.floats(0.9, 1.1))
def test_property4_cri(disabled, comp, scale):
    from services.prediction.engine import run_prediction

    rules = R.effective_from_overrides("cri", {"engine": "rule_engine", "families": {f: {"enabled": False} for f in disabled}})
    res = run_prediction(composition={k: round(v * scale, 2) for k, v in comp.items()}, ruleset=rules)
    assert res["familyCode"] not in disabled
    assert all(f["family_id"] not in disabled for f in res["allFamiliesScored"])
    assert res["ruleSet"]["checksum"] == rules.checksum


def test_round_trip_crin_saved_ruleset_recorded_in_history(knowledge_hashes):
    from apps.crin.models import CRINAnalysisHistory
    from services.crin.engine import run_crin_prediction

    baseline = run_crin_prediction(spectra=[CR_MN, CR_MN], case_info={"particle_location": "Z Hole"})
    meta = R.save_ruleset("crin", {"families": {"CRIN-F6": {"enabled": False},
                                                "CRIN-F4": {"components": ["MAGNET_CORE", "MAGNET_SLEEVE", "ARMATURE_PLATE"]}}})
    res = run_crin_prediction(spectra=[CR_MN, CR_MN], case_info={"particle_location": "Z Hole"})
    assert res["ruleSet"]["version"] == meta["version"]
    for p in res.get("particles", []):
        assert "MAGNET_HOUSING" not in [c["component_id"] for c in p["candidateComponents"]]
    stored = json.loads(CRINAnalysisHistory.objects.using("crin").get(id=res["analysisId"]).full_result_json)
    assert stored["ruleSet"]["version"] == meta["version"]
    R.reset_ruleset("crin")
    again = run_crin_prediction(spectra=[CR_MN, CR_MN], case_info={"particle_location": "Z Hole"})
    assert again["familyCode"] == baseline["familyCode"]
    assert [c["component_id"] for c in again["candidateComponents"]] == [c["component_id"] for c in baseline["candidateComponents"]]


def test_round_trip_cri_saved_ruleset_recorded_in_history(knowledge_hashes):
    from apps.history.models import AnalysisHistory
    from services.prediction.engine import run_prediction

    baseline = run_prediction(composition=PLAIN_CARBON)
    meta = R.save_ruleset("cri", {"engine": "rule_engine", "families": {"F1a": {"enabled": False}}})
    res = run_prediction(composition=PLAIN_CARBON)
    assert res["ruleSet"]["version"] == meta["version"] and res["familyCode"] != "F1a"
    stored = json.loads(AnalysisHistory.objects.get(id=res["analysisId"]).full_result_json)
    assert stored["ruleSet"]["version"] == meta["version"]
    R.reset_ruleset("cri")
    again = run_prediction(composition=PLAIN_CARBON)
    assert again["familyCode"] == baseline["familyCode"] and again["ruleSet"]["version"] == meta["version"] + 1
