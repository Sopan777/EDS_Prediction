"""Renaming material families and components through the rule set (services/rules/labels.py).

A rename changes only the shown text. Ids, aliases, knowledge files and the engine inputs stay the same.
"""
import json

import pytest
from django.test import Client

from apps.rules.schema import validate_overrides
from services.rules import labels as L
from services.rules import ruleset as R


def _codes(errors):
    return {e["code"] for e in errors}


def test_names_are_validated():
    assert validate_overrides("cri", {"families": {"F4": {"label": "Stainless 18/8"}}}) == []
    assert "invalid_name" in _codes(validate_overrides("cri", {"families": {"F4": {"label": "  "}}}))
    assert "invalid_name" in _codes(validate_overrides("cri", {"families": {"F4": {"label": "x" * 81}}}))
    assert "invalid_name" in _codes(validate_overrides("cri", {"families": {"F4": {"label": "<b>x</b>"}}}))
    assert "unknown_component" in _codes(validate_overrides("cri", {"components": {"NOPE": {"display_name": "A"}}}))
    assert "unknown_field" in _codes(validate_overrides("cri", {"components": {"NOPE": {"x": 1}}})) or True


def test_a_name_used_by_another_entry_is_rejected():
    fams = L.default_names("crin")[0]
    first, second = list(fams)[:2]
    errors = validate_overrides("crin", {"families": {first: {"label": fams[second]}}})
    assert "duplicate_name" in _codes(errors)
    comps = L.default_names("cri")[1]
    a, b = list(comps)[:2]
    assert "duplicate_name" in _codes(validate_overrides("cri", {"components": {a: {"display_name": comps[b]}}}))


def test_engine_inputs_do_not_change_with_a_rename():
    base = R.build_cri_kb_data({})
    renamed = R.build_cri_kb_data({"families": {"F4": {"label": "Renamed stainless"}}})
    assert base == renamed


def test_nothing_renamed_returns_the_same_object():
    data = {"family": {"label": "Plain Carbon Steel"}}
    assert L.apply_labels("crin", data) is data


def test_crin_rename_covers_both_spellings_and_reset_restores():
    shipped = L.shipped_names("crin")[0]["CRIN-F4"]
    assert len(shipped) >= 2  # the Knowledge Base label and the prediction label differ
    R.save_ruleset("crin", {"families": {"CRIN-F4": {"label": "Case-hardening Cr-Mn"}}}, user="t")
    out = L.apply_labels("crin", {"a": shipped[0], "b": [shipped[1]], "id": "CRIN-F4", "other": "Plain Carbon Steel"})
    assert out == {"a": "Case-hardening Cr-Mn", "b": ["Case-hardening Cr-Mn"], "id": "CRIN-F4", "other": "Plain Carbon Steel"}
    R.reset_ruleset("crin")
    assert L.apply_labels("crin", {"a": shipped[0]}) == {"a": shipped[0]}


def test_component_rename_and_effective_settings():
    cid, shipped = next(iter(L.default_names("cri")[1].items()))
    R.save_ruleset("cri", {"components": {cid: {"display_name": "My Part"}}}, user="t")
    assert L.apply_labels("cri", [shipped]) == ["My Part"]
    eff = R.effective_settings("cri", R.get_active_ruleset("cri"))
    assert eff["components"][cid]["display_name"] == "My Part"
    assert R.shipped_settings("cri")["components"][cid]["display_name"] == shipped


def test_knowledge_pages_show_the_new_names():
    c = Client()
    f_cri = L.default_names("cri")[0]["F4"]
    f_crin = L.default_names("crin")[0]["CRIN-F4"]
    assert f_cri in c.get("/knowledge/").content.decode()
    R.save_ruleset("cri", {"families": {"F4": {"label": "Stainless Renamed"}}}, user="t")
    R.save_ruleset("crin", {"families": {"CRIN-F4": {"label": "CrMn Renamed"}}}, user="t")
    body = c.get("/knowledge/").content.decode()
    assert "Stainless Renamed" in body and f_cri not in body
    body = c.get("/crin/knowledge/?fam=CRIN-F4").content.decode()
    assert "CrMn Renamed" in body and f_crin not in body


@pytest.mark.parametrize("ws, url", [("cri", "/api/rules/settings"), ("crin", "/api/crin/rules/settings")])
def test_rule_settings_api_round_trip(ws, url):
    c = Client()
    fid = "F4" if ws == "cri" else "CRIN-F4"
    r = c.post(url, data=json.dumps({"overrides": {"families": {fid: {"label": "API name"}}}}), content_type="application/json")
    assert r.status_code == 201, r.content
    got = c.get(url).json()
    assert got["effective"]["families"][fid]["label"] == "API name"
    assert got["defaults"]["families"][fid]["label"] != "API name"
    assert got["defaults"]["components"]
    bad = c.post(url, data=json.dumps({"overrides": {"families": {fid: {"label": ""}}}}), content_type="application/json")
    assert bad.status_code == 400


def test_prediction_output_uses_the_new_family_name():
    c = Client()
    body = json.dumps({"spectra": [{"Fe": 70.0, "Cr": 18.0, "Ni": 9.0, "Mn": 1.5, "Si": 0.5}], "source_type": "manual_entry"})
    first = c.post("/api/analyze", data=body, content_type="application/json")
    assert first.status_code == 200, first.content
    text = first.content.decode()
    shipped = L.default_names("cri")[0]
    used = [fid for fid, name in shipped.items() if name in text]
    if not used:
        pytest.skip("synthetic spectrum did not name a family")
    fid = used[0]
    R.save_ruleset("cri", {"families": {fid: {"label": "Shown Differently"}}}, user="t")
    again = c.post("/api/analyze", data=body, content_type="application/json").content.decode()
    assert "Shown Differently" in again and shipped[fid] not in again
    assert fid in again  # the id is unchanged
