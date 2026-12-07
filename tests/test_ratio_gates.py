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


KB = {"cri": ("/knowledge/?family=F4", "/api/rules/settings", "F4"),
      "crin": ("/crin/knowledge/?tab=families&fam=CRIN-F3", "/api/crin/rules/settings", "CRIN-F3")}


@pytest.mark.parametrize("ws", ["cri", "crin"])
def test_both_knowledge_bases_have_the_same_rules_editor(ws):
    """One editor, the same on CRI and CRIN: a Prediction Rules tab, the same gates tab and the same edit buttons."""
    url, api, fid = KB[ws]
    html = Client().get(url).content.decode("utf-8")
    for text in ('id="tab-btn-rules"', 'id="kb-view-rules"', 'id="rules-settings-root"', f'data-api="{api}"',
                 "js/rules_editor.js", 'id="tab-btn-gates"', "Ratio gates by material family",
                 f'data-edit-rules="{fid}"', 'data-section="ratios"', 'data-section="bands"', 'data-section="components"',
                 "Edit rules for this family"):
        assert text in html, f"{ws}: missing {text!r}"
    for gone in ("kb_ratio_editor.js", 'id="gate-editor"', "/settings/rules/", "/gates/", "Customize Family &amp; Bands",
                 "Stoichiometric Gates ("):
        assert gone not in html, f"{ws}: still has {gone!r}"


def test_knowledge_pages_show_the_gates_the_engine_uses():
    c = Client()
    html = c.get("/knowledge/?family=F4").content.decode("utf-8")
    assert "Cr / Ni" in html
    R.save_ruleset("cri", {"families": {"F4": {"ratios": [_gate("Cr", "Ni", 1.4, 3.2, "kept"), _gate("Cr", "Mn", 0.5, 2.5, "edited here")]}}}, user="t")
    html = c.get("/knowledge/?family=F4").content.decode("utf-8")
    assert "Cr / Mn" in html and "edited here" in html and "Edited" in html


def test_knowledge_pages_show_edited_bands_and_components():
    """The Families tab shows what the engine uses after a rule-set change, on both sites."""
    c = Client()
    R.save_ruleset("crin", {"families": {"CRIN-F3": {"element_bands": {"Cr": {"min": 1.11, "max": 9.99}}}}}, user="t")
    html = c.get("/crin/knowledge/?tab=families&fam=CRIN-F3").content.decode("utf-8")
    assert "1.11%" in html and "9.99%" in html
    shipped = R.shipped_settings("cri")["families"]["F4"]["components"]
    R.save_ruleset("cri", {"families": {"F4": {"components": list(reversed(shipped)), "low_prior_components": []}}}, user="t")
    html = c.get("/knowledge/?family=F4").content.decode("utf-8")
    grid = html.split('id="family-components-grid"', 1)[1].split("</div>\n    </div>", 1)[0]
    from services.rules.labels import display_labels
    names = display_labels("cri")[1]
    assert grid.index(names[shipped[-1]]) < grid.index(names[shipped[0]])


def test_a_gate_that_a_discriminator_needs_cannot_be_removed():
    errors = validate_overrides("cri", {"families": {"F4": {"ratios": []}}})
    assert errors and "discriminator" in errors[0]["message"] and "Cr/Ni" in errors[0]["message"]


def test_settings_points_to_the_knowledge_base_for_rules():
    for url, kb in (("/settings/", "/knowledge/?tab=rules"), ("/crin/settings/", "/crin/knowledge/?tab=rules")):
        html = Client().get(url).content.decode("utf-8")
        assert f'href="{kb}"' in html and "/settings/rules/" not in html
