"""Tests for rule_engine/historic_labels.py (CRI label vocabulary, design A.3)."""
import json
from pathlib import Path

import pytest

from rule_engine.historic_labels import (
    EXTRA_CLASSES, HISTORIC_ONLY_COMPONENTS, cri_complaint_id, normalize_cri_chemistry, normalize_cri_location, parse_cri_component_sources,
)

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("name,expected", [
    ("CRI/0 Km/0Km CRI.I. 24-51 Particle In Z Hole (SMIL) .....11.doc.txt", "CRI.I.24-51"),
    ("CRI/CRI.Z. 25-09 Particle on Nozzle Top (Sr.No-3371-3) ....04.doc.txt", "CRI.Z.25-09"),
    ("0km_M&M_CRI.I.24.70_113 Armature Bolt and Valve Spring Particle.fromdoc.docx", "CRI.I.24-70"),
    ("Field CRI.I. 26-108 Particle In IC Stud (ISUZU) ......14.pdf", "CRI.I.26-108"),
])
def test_complaint_ids(name, expected):
    assert cri_complaint_id(name) == expected


def test_complaint_id_fallbacks():
    assert cri_complaint_id("no id here.doc", report_no=":CC-CRI-QMM2-FI250304") == "RPT:CC-CRI-QMM2-FI250304"
    assert cri_complaint_id("no id here.doc").startswith("UNK:")


def test_component_sources_order_and_ids():
    out = parse_cri_component_sources("Injector body , IC Stud, NR Nut, Magnet core")
    assert out["components"] == ["CRI_INJECTOR_BODY", "IC_STUD", "NR_NUT", "MAGNET_CORE"]
    assert out["uncertain"] == []


def test_nhb_and_body_are_uncertain_injector_body():
    out = parse_cri_component_sources("NHB, VSS")
    assert out["components"] == ["CRI_INJECTOR_BODY", "VSS"] and out["uncertain"] == ["CRI_INJECTOR_BODY"]
    out = parse_cri_component_sources("Body, IC Stud , Filter, NR Nut, Magnet nut")
    assert out["components"][:3] == ["CRI_INJECTOR_BODY", "IC_STUD", "EDGE_FILTER"]
    assert "CRI_INJECTOR_BODY" in out["uncertain"]


def test_unmapped_tokens_are_not_relabelled():
    out = parse_cri_component_sources("Jigs, Trolley bed, Crown cap")
    assert out["components"] == [] and out["unresolved"] == ["jigs", "trolley bed", "crown cap"]


def test_historic_only_components_are_mapped():
    out = parse_cri_component_sources("Inlet connector, Nozzle body, VSS")
    assert out["components"] == ["IC_STUD", "NOZZLE_BODY", "VSS"] and out["unresolved"] == []


def test_explicit_no_source():
    assert parse_cri_component_sources("Nil")["components"] == []
    assert parse_cri_component_sources("--")["components"] == []


def test_component_ids_exist_in_cri_fingerprints():
    from rule_engine.historic_labels import COMPONENT_PATTERNS

    fps = json.loads((ROOT / "rule_engine/knowledge/component_fingerprints.json").read_text(encoding="utf-8"))
    known = set(fps.get("components", fps))
    for _, cid, _ in COMPONENT_PATTERNS:
        assert cid in known or cid in HISTORIC_ONLY_COMPONENTS, cid


@pytest.mark.parametrize("text,fam", [
    ("Iron", "F1a"), ("Plain C steel", "F1a"), ("Leaded plain C", "F1a"), ("carbon base", "EXTERNAL"), ("Carbon base steel", "F1a"),
    ("1.5 Mn plain C steel", "F1b"), ("1.2 Mn steel ( plain", "F1b"), ("ETG100", "F1b"),
    ("100Cr6 , ball", "F2"), ("Sl2b17", "F3"), ("SS 302/304", "F4"), ("Cu-Sn", "F6a"),
    ("Zn flake", "F8a"), ("Zinc- Mn", "F8b"), ("ZnP flake", "F8b"), ("Spring steel", "F1c"),
    ("Nonmetallic", "EXTERNAL"), ("Refractory", "EXTERNAL"), ("Al alloy", "EXTERNAL"), ("carbon base non", "EXTERNAL"),
    ("Cr-Mn steel", "CRMN"), ("Cr \u2013 Mn steel", "CRMN"), ("Low alloy steel (Cr-Mn-Si)", "CRMN"), ("Sl48", "F1b"),
    ("Brass", "F6a"), ("Dirt / dust, Fuel Deposit", "EXTERNAL"), ("Caron Base", "EXTERNAL"), ("Cr Ni Steel", ""), ("", ""), (None, ""),
])
def test_chemistry(text, fam):
    assert normalize_cri_chemistry(text) == fam


def test_chemistry_family_ids_exist():
    mats = json.loads((ROOT / "rule_engine/knowledge/materials.json").read_text(encoding="utf-8"))
    from rule_engine.historic_labels import CHEMISTRY_RULES
    for _, fam in CHEMISTRY_RULES:
        assert fam == "EXTERNAL" or fam in EXTRA_CLASSES or fam in mats["families"], fam


@pytest.mark.parametrize("text,group", [
    ("In IC Stud", "IC_STUD"), ("Z Hole", "Z_HOLE"), ("NB Seat Area", "NB_SEAT"),
    ("Particles On AH. Plate", "ARMATURE"), ("Bar Filter Cone", "BAR_FILTER"), ("At Filter", "BAR_FILTER"),
    ("Nozzle Top", "OTHER"), (None, "OTHER"),
])
def test_location(text, group):
    assert normalize_cri_location(text) == group
