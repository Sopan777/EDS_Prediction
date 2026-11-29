"""Rule-set schema validator (apps/rules/schema.py, design C.2, Property 3)."""
import copy

import pytest
from hypothesis import given, settings, strategies as st

from apps.rules.schema import known_components, known_families, validate_overrides


def codes(errors):
    return {(e["field"], e["code"]) for e in errors}


def test_empty_document_is_valid():
    assert validate_overrides("cri", {}) == []
    assert validate_overrides("crin", {}) == []


def test_min_gt_max():
    errs = validate_overrides("crin", {"families": {"CRIN-F4": {"element_bands": {"Cr": {"min": 2.2, "max": 0.6}}}}})
    assert ("families.CRIN-F4.element_bands.Cr", "min_gt_max") in codes(errs)
    assert "min (2.2) must be <= max (0.6)" in errs[0]["message"]


@pytest.mark.parametrize("payload,field,code", [
    ({"engine": "magic"}, "engine", "invalid_choice"),
    ({"engine": 3}, "engine", "invalid_type"),
    ({"families": {"F99": {"enabled": False}}}, "families.F99", "unknown_family"),
    ({"families": {"F1a": {"element_bands": {"Xx": {"min": 0, "max": 1}}}}}, "families.F1a.element_bands.Xx", "unknown_element"),
    ({"families": {"F1a": {"element_bands": {"Mn": {"min": -1, "max": 1}}}}}, "families.F1a.element_bands.Mn.min", "out_of_range"),
    ({"families": {"F1a": {"element_bands": {"Mn": {"min": "abc", "max": 1}}}}}, "families.F1a.element_bands.Mn.min", "invalid_type"),
    ({"families": {"F1a": {"components": ["NOPE"]}}}, "families.F1a.components[0]", "unknown_component"),
    ({"families": {"F1a": {"components": ["MAGNET_CORE", "MAGNET_CORE"]}}}, "families.F1a.components", "duplicate_component"),
    ({"families": {"F1a": {"components": ["MAGNET_CORE"], "low_prior_components": ["MAGNET_CORE"]}}},
     "families.F1a.low_prior_components", "duplicate_component"),
    ({"families": {"F1a": {"colour": "red"}}}, "families.F1a.colour", "unknown_field"),
    ({"families": {"F1a": {"enabled": "no"}}}, "families.F1a.enabled", "invalid_type"),
    ({"component_prior_weight": 1.5}, "component_prior_weight", "probability_out_of_range"),
    ({"location_prior_weight": 3}, "location_prior_weight", "out_of_range"),
    ({"abstention": {"cri": {"min_margin": 2}}}, "abstention.cri.min_margin", "probability_out_of_range"),
    ({"abstention": {"cri": {"foo": 0.1}}}, "abstention.cri.foo", "unknown_field"),
    ({"surprise": 1}, "surprise", "unknown_field"),
])
def test_cri_error_codes(payload, field, code):
    assert (field, code) in codes(validate_overrides("cri", payload)), validate_overrides("cri", payload)


@pytest.mark.parametrize("payload,field,code", [
    ({"abstention": {"crin": {"identified_min_p": 0.5, "ambiguous_min_p": 0.6}}}, "abstention.crin.ambiguous_min_p", "threshold_order"),
    ({"abstention": {"crin": {"ood_l1_pct": 0}}}, "abstention.crin.ood_l1_pct", "out_of_range"),
    ({"families": {"CRIN-F4": {"components": ["INJECTOR_BODY", "NO_INJECTOR_SOURCE"]}}}, None, None),
])
def test_crin_error_codes(payload, field, code):
    errs = validate_overrides("crin", payload)
    if field is None:
        assert errs == []
    else:
        assert (field, code) in codes(errs), errs


def test_disabling_every_family_is_rejected():
    for ws in ("cri", "crin"):
        payload = {"families": {f: {"enabled": False} for f in known_families(ws)}}
        assert ("families", "empty_rule_set") in codes(validate_overrides(ws, payload))


def test_not_an_object():
    assert validate_overrides("cri", [1, 2])[0]["code"] == "invalid_type"


# ---------------------------------------------------------------------------
# Property 3: accepts exactly the valid documents; every mutation is reported at its path
# ---------------------------------------------------------------------------
@st.composite
def valid_documents(draw, ws):
    fams = sorted(known_families(ws))
    comps = sorted(known_components(ws))
    doc = {}
    if draw(st.booleans()):
        doc["engine"] = draw(st.sampled_from(["rule_engine", "historic_model", "combined"]))
    chosen = draw(st.lists(st.sampled_from(fams), max_size=3, unique=True))
    fam_doc = {}
    for i, fid in enumerate(chosen):
        spec = {}
        if i > 0 and draw(st.booleans()):
            spec["enabled"] = False
        if draw(st.booleans()):
            lo = draw(st.floats(0, 50, allow_nan=False))
            hi = draw(st.floats(lo, 100, allow_nan=False))
            spec["element_bands"] = {draw(st.sampled_from(["Cr", "Mn", "Si", "Ni"])): {"min": lo, "max": hi}}
        if draw(st.booleans()):
            picked = draw(st.lists(st.sampled_from(comps), max_size=4, unique=True))
            spec["components"] = picked[:2]
            spec["low_prior_components"] = picked[2:]
        fam_doc[fid] = spec
    if fam_doc:
        doc["families"] = fam_doc
    if ws == "crin" and draw(st.booleans()):
        doc["location_prior_weight"] = draw(st.floats(0, 2, allow_nan=False))
    if ws == "cri" and draw(st.booleans()):
        doc["component_prior_weight"] = draw(st.floats(0, 1, allow_nan=False))
    return doc


MUTATIONS = {
    "bad_engine": lambda d: (d.__setitem__("engine", "x"), "engine"),
    "unknown_key": lambda d: (d.__setitem__("zzz", 1), "zzz"),
    "bad_weight": lambda d: (d.__setitem__("component_prior_weight", 7), "component_prior_weight"),
}


@settings(max_examples=60, deadline=None)
@given(st.sampled_from(["cri", "crin"]).flatmap(lambda ws: st.tuples(st.just(ws), valid_documents(ws))),
       st.sampled_from(sorted(MUTATIONS) + ["band_swap", "none"]))
def test_property3(ws_doc, mutation):
    ws, doc = ws_doc
    assert validate_overrides(ws, doc) == [], validate_overrides(ws, doc)
    if mutation == "none":
        return
    bad = copy.deepcopy(doc)
    if mutation == "band_swap":
        fid = sorted(known_families(ws))[0]
        bad.setdefault("families", {}).setdefault(fid, {})["element_bands"] = {"Cr": {"min": 5.0, "max": 1.0}}
        path = f"families.{fid}.element_bands.Cr"
    else:
        _, path = MUTATIONS[mutation](bad)
    errs = validate_overrides(ws, bad)
    assert errs and any(e["field"] == path for e in errs), (path, errs)
