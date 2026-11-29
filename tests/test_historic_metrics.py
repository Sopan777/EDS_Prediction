"""Tests for training/historic_metrics.py (shared metrics and grouped folds, Property 7)."""
from hypothesis import given, settings, strategies as st

from training.historic_metrics import (
    MIN_EVAL_SUPPORT, fold_of, per_component_recall, score, score_records, split_sites,
)


def test_score_on_hand_made_set():
    sites = {
        "a": {"family_code": "F1a", "components": "MAGNET_CORE|IC_STUD", "location": "x"},
        "b": {"family_code": "F2", "components": "VALVE_PIECE", "location": "x"},
        "c": {"family_code": "EXTERNAL", "components": "", "location": "x"},
    }
    spectra = {k: [1] for k in sites}
    preds = {"a": ("F1a", ["IC_STUD", "MAGNET_CORE"]), "b": ("F1a", ["ARMATURE_BOLT", "C_SHIM", "VALVE_PIECE"]),
             "c": ("ABSTAIN", [])}
    order = iter(["a", "b", "c"])
    res = score(lambda sp, loc: preds[next(order)], sites, spectra)
    assert res["family_acc"] == round(2 / 3, 4)
    assert res["comp_hit@1"] == 0.5 and res["comp_hit@3"] == 1.0 and res["comp_first@1"] == 0.0


def test_score_records_matches_score_and_reports_recall():
    recs = [{"truth_family": "F1a", "pred_family": "F1a", "truth_components": ["MAGNET_CORE"],
             "pred_components": ["MAGNET_CORE", "IC_STUD"]} for _ in range(MIN_EVAL_SUPPORT)]
    recs.append({"truth_family": "F1a", "pred_family": "ABSTAIN", "truth_components": ["CRI_INJECTOR_BODY"],
                 "pred_components": ["DOWEL_PIN", "VALVE_NUT", "CRI_INJECTOR_BODY"]})
    res = score_records(recs)
    assert res["family_acc"] == round(5 / 6, 4)
    assert res["per_component_recall"]["MAGNET_CORE"] == {"n": 5, "hit@1": 1.0, "hit@3": 1.0}
    assert res["per_component_recall"]["CRI_INJECTOR_BODY"] == "insufficient data (n=1)"


def test_insufficient_data_threshold():
    recs = [{"truth_components": ["X"], "pred_components": ["X"]}] * (MIN_EVAL_SUPPORT - 1)
    assert per_component_recall(recs)["X"].startswith("insufficient data (n=")


def test_fold_of_matches_crin_model_builder():
    from training.build_crin_historic_model import fold_of as crin_fold_of

    for rid in ("CRIN.I.23-49", "CRI.I.24-51", "UNK:x"):
        for k in (2, 5, 7):
            assert fold_of(rid, k) == crin_fold_of(rid, k)


@settings(max_examples=100, deadline=None)
@given(st.lists(st.tuples(st.text(min_size=1, max_size=12), st.integers(0, 5)), min_size=1, max_size=60),
       st.integers(2, 8))
def test_property7_grouped_folds_never_leak(rows, k):
    sites = {f"{rid}|{i}|{j}": {"report_id": rid} for j, (rid, i) in enumerate(rows)}
    folds = {}
    for key, s in sites.items():
        folds.setdefault(s["report_id"], set()).add(fold_of(s["report_id"], k))
    assert all(len(f) == 1 for f in folds.values())
    for fold in range(k):
        train, test = split_sites(sites, fold, k)
        assert not ({s["report_id"] for s in train.values()} & {s["report_id"] for s in test.values()})
        assert len(train) + len(test) == len(sites)
