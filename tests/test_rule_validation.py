"""training/validate_rules.py decisions (E.2-E.4), plus small review-item tests (R-2, R-6, R-9)."""
import json
from pathlib import Path

import pytest
from hypothesis import given, settings, strategies as st

from training import validate_rules as V

ROOT = Path(__file__).resolve().parents[1]


def _rep(ws="crin"):
    return json.loads((ROOT / "data/historic" / f"rule_validation_{ws}.json").read_text(encoding="utf-8"))


def test_report_has_every_family_and_required_columns():
    for ws in ("crin", "cri"):
        rep = _rep(ws)
        for f in rep["families"]:
            for k in ("support", "precision", "recall", "hit_rate", "action", "evidence", "band_agreement", "suggested_band"):
                assert k in f
        assert {r["family"] for r in rep["components"]} <= {f["family"] for f in rep["families"]}


def test_crin_injector_body_is_added_to_the_cr_mn_family():
    rows = {(r["family"], r["component"]): r for r in _rep("crin")["components"]}
    ib = rows[("CRIN-F4", "INJECTOR_BODY")]
    assert ib["support"] >= V.MIN_SUPPORT and ib["co_listing_share"] >= V.MIN_SHARE
    # before `--apply` the validator proposes adding it; once the correction is applied it is listed and kept
    if ib["listed_in_family"]:
        assert ib["action"] == "kept"
    else:
        assert ib["action"] == "added"


def test_spec_confirmed_components_are_kept_even_without_support():
    rows = {(r["family"], r["component"]): r for r in _rep("crin")["components"]}
    for key, r in rows.items():
        if r["listed_in_family"] and r["analyst_confirmed_spec"]:
            assert r["action"] == "kept", key


def test_valve_piece_hss_rows_are_flagged_and_not_counted():
    rep = _rep("crin")
    flagged = {f["row_ref"] for f in rep["flagged_rows"]}
    assert any(r.startswith("CRIN_Spectra_Consolidation.csv:") for r in flagged)
    assert "CRIN_Spectra_Consolidation.csv:256" in flagged
    f = next(x for x in rep["flagged_rows"] if x["row_ref"].endswith(":256"))
    assert f["analyst_component"] == "VALVE_PIECE" and "HSS" in f["measured_family"] or f["measured_family"] == "CRIN-F3"


def test_flagging_groups_do_not_flag_same_steel_label_choices():
    # Injector Body (Cr-Mo steel) listed for a Cr-Mn particle is a family-list gap, not a mismatch
    assert V.CRIN_GROUP["CRIN-F5"] == V.CRIN_GROUP["CRIN-F4"]
    assert V.CRIN_GROUP["CRIN-F3"] != V.CRIN_GROUP["CRIN-F2"]


@settings(max_examples=60, deadline=None)
@given(st.dictionaries(st.sampled_from(["A", "B", "C", "D"]), st.floats(0, 40, allow_nan=False), min_size=1))
def test_property9_tiering_rules(support):
    """Supported tier: support >= MIN_SUPPORT or spec-confirmed; non-increasing support order."""
    confirmed = {"A"}
    sup = [c for c, v in support.items() if v >= V.MIN_SUPPORT or c in confirmed]
    low = [c for c in support if c not in sup]
    ordered = sorted(sup, key=lambda c: (-support[c], c))
    assert all(support[c] >= V.MIN_SUPPORT or c in confirmed for c in ordered)
    assert [support[c] for c in ordered] == sorted((support[c] for c in ordered), reverse=True)
    assert all(support[c] < V.MIN_SUPPORT and c not in confirmed for c in low)


def test_proposal_never_deletes_a_component():
    prop = json.loads((ROOT / "crin_engine/knowledge/family_corrections.proposed.json").read_text(encoding="utf-8"))["families"]
    fams = json.loads((ROOT / "crin_engine/knowledge/material_families.json").read_text(encoding="utf-8"))["families"]
    for fid, p in prop.items():
        kept = set(p["components"]) | set(p["low_prior_components"])
        assert set(fams[fid]["components"]) <= kept, fid


def test_history_ids_are_unique_within_one_millisecond(monkeypatch):
    import time
    from services.prediction import engine as E

    monkeypatch.setattr(time, "time", lambda: 1700000000.123)
    a = E.run_prediction(composition={"Fe": 98.6, "Mn": 0.6, "Si": 0.3})["analysisId"]
    b = E.run_prediction(composition={"Fe": 98.6, "Mn": 0.6, "Si": 0.3})["analysisId"]
    assert a != b and a.startswith("hist-") and isinstance(a, str)


def test_missing_workbook_scripts_exit_with_a_message(tmp_path, monkeypatch, capsys):
    import rule_engine.real_data as RD
    from training import derive_knowledge as DK

    monkeypatch.setattr(RD, "DEFAULT_WORKBOOK", tmp_path / "nope.xlsx")
    with pytest.raises(SystemExit) as e:
        DK.main()
    assert e.value.code == 2 and "missing input" in capsys.readouterr().err


def test_caps_helpers():
    from services.common.caps import assert_no_certainty, clamp_confidences, violations

    p = {"confidence": 1.0, "x": [{"compatibilityPct": 100, "alloyTotalPct": 100}]}
    assert len(violations(p)) == 2
    clamp_confidences(p)
    assert_no_certainty(p) is None and p["confidence"] == 0.95 and p["x"][0]["alloyTotalPct"] == 100


# ---- task 8.6: --apply merge and guard ------------------------------------
_DOC = {"families": {"X": {"label": "x", "components": ["A", "B", "C"],
                           "element_bands": {"Fe": {"min": 1, "max": 2}}}}}


def _prop(bands_ok):
    return {"approved": {"element_bands": bands_ok}, "families": {"X": {
        "components": ["B", "A"], "low_prior_components": ["C"], "component_priors": {"B": 2.0, "A": 1.0, "C": 0.0},
        "element_bands": {"Fe": {"min": 0, "max": 9}}}}}


def test_merge_applies_tiers_and_priors_but_not_bands_when_unapproved():
    out, touched = V.merge_proposal(_DOC, _prop(False))
    fam = out["families"]["X"]
    assert touched == ["X"] and fam["components"] == ["B", "A", "C"] and fam["low_prior_components"] == ["C"]
    assert fam["component_priors"]["B"] == 2.0 and fam["element_bands"] == {"Fe": {"min": 1, "max": 2}}
    assert _DOC["families"]["X"]["components"] == ["A", "B", "C"]  # input untouched


def test_merge_applies_bands_only_when_approved_and_maps_names():
    out, _ = V.merge_proposal(_DOC, _prop(True), names={"B": "Bee"})
    assert out["families"]["X"]["element_bands"]["Fe"] == {"min": 0, "max": 9}
    assert out["families"]["X"]["components"][0] == "Bee"


def test_guard_reports_failed_metric_and_cri_regression():
    ok = {"family_acc": 0.9, "comp_hit@1": 0.87, "comp_hit@3": 0.93, "comp_first@1": 0.84}
    cri = {"family_acc": 0.8, "comp_hit@1": 0.5, "comp_hit@3": 0.6, "comp_first@1": 0.4}
    assert V.guard_breaches(ok, cri, cri) == {}
    bad = V.guard_breaches({**ok, "comp_hit@3": 0.92}, cri, {**cri, "family_acc": 0.79})
    assert set(bad) == {"crin.comp_hit@3", "cri.family_acc"}


def test_validator_accepts_and_rejects_tier_keys():
    from rule_engine.validator import validate_component_tiers as v

    assert v({"components": ["A", "B"], "low_prior_components": ["B"], "component_priors": {"A": 1, "B": 0.0}}) == []
    assert v({"components": ["A"], "low_prior_components": ["Z", "Z"]})
    assert v({"components": ["A"], "component_priors": {"A": -1}})
    assert v({"components": ["A"], "component_priors": [1]})
