"""Ratio gates are editable on the Knowledge Base page through the rule set (CRI and CRIN)."""
import json

import pytest
from django.test import Client

from apps.rules.schema import validate_overrides
from services.rules import ruleset as R

STAINLESS = {"Fe": 70.0, "Cr": 18.0, "Ni": 9.0, "Mn": 1.5, "Si": 0.5}


def _codes(errors):
    return {e["code"] for e in errors}


def _gate(num="Cr", den="Ni", lo=1.4, hi=3.2, note="x"):
    return {"num": num, "den": den, "min": lo, "max": hi, "note": note}


def test_ratio_validation():
    assert validate_overrides("cri", {"families": {"F4": {"ratios": [_gate()]}}}) == []
    assert validate_overrides("crin", {"families": {"CRIN-F4": {"ratios": [_gate("Cr", "Mn", 0.1, 5)]}}}) == []
    assert validate_overrides("crin", {"families": {"CRIN-F3": {"ratios": []}}}) == []  # no gates at all is allowed
    bad = {
        "same": _gate("Cr", "Cr"), "unknown": _gate("Xx", "Ni"), "order": _gate(lo=3, hi=1),
        "negative": _gate(lo=-1), "text": {**_gate(), "min": "a"}, "note": _gate(note="<b>"),
    }
    expect = {"same": "same_element", "unknown": "unknown_element", "order": "min_gt_max", "negative": "out_of_range",
              "text": "invalid_type", "note": "invalid_name"}
    for key, gate in bad.items():
        assert expect[key] in _codes(validate_overrides("crin", {"families": {"CRIN-F4": {"ratios": [gate]}}})), key
    assert "duplicate_ratio" in _codes(validate_overrides("crin", {"families": {"CRIN-F4": {"ratios": [_gate(), _gate()]}}}))
    assert "too_many" in _codes(validate_overrides("crin", {"families": {"CRIN-F4": {"ratios": [_gate("Cr", "Mn")] * 13}}}))
    assert "invalid_type" in _codes(validate_overrides("crin", {"families": {"CRIN-F4": {"ratios": "Cr/Ni"}}}))


def test_shipped_ratios_are_listed_in_the_common_shape():
    cri = R.shipped_settings("cri")["families"]["F4"]["ratios"]
    assert cri and set(cri[0]) == {"num", "den", "min", "max", "note"} and (cri[0]["num"], cri[0]["den"]) == ("Cr", "Ni")
    crin = R.shipped_settings("crin")["families"]["CRIN-F3"]["ratios"]
    assert crin and crin[0]["num"] and crin[0]["den"]


def test_cri_override_reaches_the_engine_knowledge_base():
    base = R.build_cri_kb_data({})["families"]["F4"]["ratios"]
    new = R.build_cri_kb_data({"families": {"F4": {"ratios": [_gate("Cr", "Ni", 5, 6, "tight")]}}})["families"]["F4"]["ratios"]
    assert base[0]["ratio"] == "Cr/Ni" and new == [{"ratio": "Cr/Ni", "min": 5.0, "max": 6.0, "rationale": "tight"}]


def test_cri_gate_decides_a_prediction():
    from rule_engine.scoring import predict_spectrum
    R.save_ruleset("cri", {"engine": "rule_engine"}, user="t")
    kb = R.build_cri_kb(R.get_active_ruleset("cri"))
    before = {f.family_id: f for f in predict_spectrum(STAINLESS, knowledge=kb).families}
    assert before["F4"].verdict.value != "contradicted"
    R.save_ruleset("cri", {"engine": "rule_engine", "families": {"F4": {"ratios": [_gate("Cr", "Ni", 5, 6)]}}}, user="t")
    kb = R.build_cri_kb(R.get_active_ruleset("cri"))
    after = {f.family_id: f for f in predict_spectrum(STAINLESS, knowledge=kb).families}
    assert after["F4"].verdict.value == "contradicted"
    assert any("Cr/Ni" in b for b in after["F4"].blocking)


def test_crin_override_reaches_the_engine_families():
    base = R.build_crin_families(R.default_rules("crin"))["families"]["CRIN-F4"].get("ratios", [])
    assert base == []
    R.save_ruleset("crin", {"families": {"CRIN-F4": {"ratios": [_gate("Cr", "Mn", 5, 6)]}}}, user="t")
    fam = R.build_crin_families(R.get_active_ruleset("crin"))["families"]["CRIN-F4"]
    assert fam["ratios"] == [{"num": "Cr", "den": "Mn", "min": 5, "max": 6, "note": "x"}]
    from crin_engine.material_families import predict_crin_material_family
    values = {"Fe": 97.2, "Cr": 1.0, "Mn": 0.85, "Si": 0.9}
    res = predict_crin_material_family(values, families=R.build_crin_families(R.get_active_ruleset("crin")))
    scored = {c["family_id"] if "family_id" in c else c.get("code"): c for c in res.get("candidate_families", [])}
    assert "CRIN-F4" not in scored or not scored["CRIN-F4"].get("passed", True) or res["top_family"] != "CRIN-F4"


@pytest.mark.parametrize("ws, url, fid", [("cri", "/api/rules/settings", "F4"), ("crin", "/api/crin/rules/settings", "CRIN-F4")])
def test_save_through_the_api_and_back(ws, url, fid):
    c = Client()
    keep = [_gate("Cr", "Ni", 1.4, 3.2, "kept")] if ws == "cri" else []  # F4 names Cr/Ni as a discriminator
    new = keep + [_gate("Cr", "Mn", 0.5, 2.5, "api")]
    doc = {"overrides": {"families": {fid: {"ratios": new}}}, "name": "Ratio gates"}
    r = c.post(url, data=json.dumps(doc), content_type="application/json")
    assert r.status_code == 201, r.content
    got = c.get(url).json()
    assert got["effective"]["families"][fid]["ratios"] == new
    assert got["defaults"]["families"][fid]["ratios"] != got["effective"]["families"][fid]["ratios"]
    bad = c.post(url, data=json.dumps({"overrides": {"families": {fid: {"ratios": [_gate("Cr", "Cr")]}}}}), content_type="application/json")
    assert bad.status_code == 400 and bad.json()["errors"][0]["field"].startswith(f"families.{fid}.ratios[0]")


def test_knowledge_pages_show_the_gates_the_engine_uses():
    c = Client()
    html = c.get("/knowledge/?family=F4").content.decode("utf-8")
    assert 'id="btn-edit-gates"' in html and 'id="gate-editor"' in html and "js/kb_ratio_editor.js" in html
    assert 'data-api="/api/rules/settings"' in html and "Cr / Ni" in html
    assert "/gates/F4/" not in html  # the old separate page is no longer linked
    R.save_ruleset("cri", {"families": {"F4": {"ratios": [_gate("Cr", "Ni", 1.4, 3.2, "kept"), _gate("Cr", "Mn", 0.5, 2.5, "edited here")]}}}, user="t")
    html = c.get("/knowledge/?family=F4").content.decode("utf-8")
    assert "Cr / Mn" in html and "edited here" in html and "Edited" in html
    crin = c.get("/crin/knowledge/?tab=families&fam=CRIN-F3").content.decode("utf-8")
    assert 'id="btn-edit-gates"' in crin and 'data-api="/api/crin/rules/settings"' in crin and "js/kb_ratio_editor.js" in crin


def test_a_gate_that_a_discriminator_needs_cannot_be_removed():
    errors = validate_overrides("cri", {"families": {"F4": {"ratios": []}}})
    assert errors and "discriminator" in errors[0]["message"] and "Cr/Ni" in errors[0]["message"]


def test_rules_page_keeps_edited_gates_when_it_saves_again():
    """The rules page rebuilds the overrides from its state; the gates must survive that."""
    import pathlib
    js = (pathlib.Path(__file__).resolve().parents[1] / "static/js/rules_settings.js").read_text(encoding="utf-8")
    assert "o.ratios = f.ratios" in js
