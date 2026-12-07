"""Probable external source: label vocabulary, model, API output (rule_engine/external_*.py)."""
import json

import pytest

from rule_engine import external_model as X
from rule_engine.external_sources import NO_EXTERNAL_SOURCE, is_no_external_source, parse_external_sources


@pytest.mark.parametrize("text, sources", [
    ("HPP", ["HPP"]),
    ("HPP, HPP sleeve , union nut", ["HPP", "HPP_SLEEVE", "HPP_UNION_NUT"]),
    ("hpp, hhp sleeve, union nut", ["HPP", "HPP_SLEEVE", "HPP_UNION_NUT"]),
    ("HPP sleeve, HPP nut", ["HPP_SLEEVE", "HPP_UNION_NUT"]),
    ("hpp pipe, union nut", ["HPP", "HPP_UNION_NUT"]),
    ("union nut, sleeve", ["HPP_UNION_NUT", "HPP_SLEEVE"]),
    ("High Pressure Connector", ["HP_CONNECTOR"]),
    ("Hi pressure connector", ["HP_CONNECTOR"]),
    ("Inlet connector", ["INLET_CONNECTOR"]),
    ("General purpose tanks and pipes.", ["TANKS_PIPES"]),
    ("Dirt / dust- grinding wheel", ["DIRT_DUST", "GRINDING_BLASTING"]),
    ("Filter paper , dusters, stationary paper", ["FIBRES_PAPER"]),
    ("Cast iron blocks at engine", ["ENGINE_CASTINGS"]),
    ("Salts , baking soda added in diesel", ["FUEL_CONTAMINANTS"]),
    ("General purpose steel, HPP", ["JIGS_FIXTURES_TOOLS", "HPP"]),
])
def test_label_vocabulary(text, sources):
    assert parse_external_sources(text)["sources"] == sources


def test_uncertain_and_empty_labels():
    assert parse_external_sources("hpp?") == {"sources": ["HPP"], "uncertain": ["HPP"], "unresolved": []}
    for t in ("--", "---", "Nil", "N. A.", "NA"):
        assert is_no_external_source(t) and parse_external_sources(t)["sources"] == []
    for t in ("??", "", "refer comment in table 1"):
        assert not is_no_external_source(t) and parse_external_sources(t)["sources"] == []


def _synthetic_model():
    bw = {el: 1.0 for el in X.FEATURES}
    rows, spectra = [], {}
    for i in range(6):  # Zn-plated steel particles from the high-pressure pipe
        rows.append({"site_key": f"zn{i}", "cls": "F8a", "location": "IC_STUD", "external_source_raw": "HPP, HPP sleeve"})
        spectra[f"zn{i}"] = [{"Fe": 60.0, "Zn": 38.0, "Mn": 1.0}]
    for i in range(6):  # plain steel from tanks
        rows.append({"site_key": f"fe{i}", "cls": "F1a", "location": "OTHER", "external_source_raw": "General purpose tanks and pipes"})
        spectra[f"fe{i}"] = [{"Fe": 99.0, "Mn": 0.5}]
    rows.append({"site_key": "n1", "cls": "F1a", "location": "OTHER", "external_source_raw": "--"})
    return X.fit(rows, spectra, bw)


def test_model_ranks_hpp_for_zn_plated_steel_and_reports_no_source_share():
    m = _synthetic_model()
    r = X.predict("cri", [{"Fe": 61.0, "Zn": 37.0, "Mn": 1.0}], "F8a", "IC_STUD", model=m)
    assert [s["id"] for s in r["sources"][:2]] == ["HPP", "HPP_SLEEVE"]
    assert r["sources"][0]["name"] == "High Pressure Pipe (HPP)"
    assert all(0 < s["share"] <= 0.95 for s in r["sources"])
    assert NO_EXTERNAL_SOURCE not in [s["id"] for s in r["sources"]]
    plain = X.predict("cri", [{"Fe": 99.0, "Mn": 0.5}], "F1a", "OTHER", model=m)
    assert plain["sources"][0]["id"] == "TANKS_PIPES" and plain["noExternalShare"] > 0
    unknown = X.predict("cri", [{"Fe": 99.0}], None, "OTHER", model=m)
    assert unknown["sources"] and "all materials" in unknown["basis"]


def test_missing_model_is_reported_not_raised():
    r = X.predict("cri", [{"Fe": 99.0}], "F1a", model={})
    assert r == {"available": False, "sources": [], "noExternalShare": 0.0,
                 "basis": "external-source model not built (training/build_external_model.py)"}


@pytest.mark.parametrize("ws", ["cri", "crin"])
def test_shipped_models_put_the_hpp_group_first_for_zn_plated_and_mn_steel(ws):
    if not X.load(ws):
        pytest.skip("external model not built")
    cls = {"cri": ("F8a", "F1b"), "crin": ("ZINC", "FREE_CUTTING")}[ws]
    for c in cls:
        top = [s["id"] for s in X.predict(ws, [{"Fe": 98.1, "Mn": 1.5, "Si": 0.3}], c, "OTHER")["sources"][:2]]
        assert top[0] in ("HPP", "HPP_SLEEVE", "HPP_UNION_NUT"), (ws, c, top)


def test_api_returns_external_sources_for_cri_and_crin(client):
    spectra = [{"Fe": 98.1, "Mn": 1.5, "Si": 0.3}, {"Fe": 98.0, "Mn": 1.55, "Si": 0.3}]
    for url in ("/api/analyze", "/api/crin/analyze"):
        r = client.post(url, data=json.dumps({"spectra": spectra}), content_type="application/json")
        assert r.status_code == 200
        x = r.json()["externalSourcePrediction"]
        assert x["available"] is True and x["sources"], url
        assert {"id", "name", "share", "historicSupport"} <= set(x["sources"][0])
    details = [{"site_name": "Particle 1"}, {"site_name": "Particle 2"}]
    two = [{"Fe": 98.1, "Mn": 1.5, "Si": 0.3}, {"C": 70.0, "O": 25.0, "Ca": 1.0, "Si": 0.5}]
    r = client.post("/api/crin/analyze", data=json.dumps({"spectra": two, "spectra_details": details}),
                    content_type="application/json").json()
    assert all("externalSourcePrediction" in p for p in r["particles"])


def test_cri_json_repredict_keeps_the_report_location(client):
    """Re-predict posts the location only inside report_metadata; it must still reach the external-source model."""
    if not X.load("cri"):
        pytest.skip("external model not built")
    s = [{"Fe": 98.1, "Mn": 1.5, "Si": 0.3}, {"Fe": 98.0, "Mn": 1.55, "Si": 0.3}]

    def run(payload):
        r = client.post("/api/analyze", data=json.dumps(payload), content_type="application/json")
        assert r.status_code == 200
        return r.json()["externalSourcePrediction"]

    def key(x):
        return x["noExternalShare"], [(i["id"], i["share"]) for i in x["sources"]]

    direct = run({"spectra": s, "location": "IC Stud"})
    via_meta = run({"spectra": s, "report_metadata": {"location": "IC Stud"}})
    none = run({"spectra": s})
    assert key(via_meta) == key(direct)
    assert none["noExternalShare"] != direct["noExternalShare"]
