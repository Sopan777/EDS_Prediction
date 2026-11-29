"""
tests/test_crin_engine.py
=========================
Unit tests for CRIN (Customer Rejection Investigation and Notification) engine:
- Component fingerprint scoring
- Negative value clamping
- High-Speed Steel (Nozzle Needle), Bearing Steel (Valve Piece), and Mn-Steel (DGV Bushing) discrimination
- Rubber/Polymer detection (O-Ring)
- Metallurgical ambiguity handling (Magnet Sleeve vs Armature Plate)
- Strict database isolation between spectral_lab.db and crin_lab.db
"""

import os
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()

from crin_engine.scoring import normalize_crin_spectrum, predict_crin_spectrum
from services.crin.engine import run_crin_prediction
from apps.history.models import AnalysisHistory
from apps.crin.models import CRINAnalysisHistory

def test_crin_negative_value_clamping():
    """Negative elemental detector drift readings must be clamped to 0.0."""
    raw = {"Fe": 92.0, "Cr": 1.0, "Mn": 0.8, "P": -0.05, "Mo": -0.49, "C": 4.0}
    metal_basis, metal_fraction, clamped = normalize_crin_spectrum(raw)
    assert clamped["P"] == 0.0
    assert clamped["Mo"] == 0.0
    assert metal_basis["P"] == 0.0
    assert metal_basis["Mo"] == 0.0
    assert metal_basis["Fe"] > 90.0

def test_crin_nozzle_needle_identification():
    """HSS (S6-5-2) with distinct Tungsten, Molybdenum, and Vanadium must identify Nozzle Needle."""
    hss_spec = {
        "Fe": 82.5,
        "W": 4.8,
        "Mo": 4.2,
        "V": 1.5,
        "Cr": 4.1,
        "C": 0.9
    }
    result = predict_crin_spectrum(hss_spec)
    assert result["component_id"] == "NOZZLE_NEEDLE"
    assert result["primary_component"] == "Nozzle Needle"
    assert result["decision"] == "IDENTIFIED"
    assert result["compatibility"] >= 0.70

def test_crin_dgv_bushing_identification():
    """ETG 100 free-cutting steel with elevated Mn must identify DGV Bushing."""
    dgv_spec = {
        "Fe": 89.0,
        "Mn": 1.50,
        "Si": 0.28,
        "C": 3.8,
        "O": 1.2
    }
    result = predict_crin_spectrum(dgv_spec)
    assert result["component_id"] == "DGV_BUSHING"
    assert result["primary_component"] == "DGV Bushing"
    assert result["decision"] == "IDENTIFIED"

def test_crin_valve_piece_identification():
    """100Cr6 bearing steel with distinct Cr and minimal Mn must identify Valve Piece."""
    valve_spec = {
        "Fe": 97.2,
        "Cr": 1.45,
        "Mn": 0.25,
        "Si": 0.28
    }
    result = predict_crin_spectrum(valve_spec)
    assert result["component_id"] == "VALVE_PIECE"
    assert result["primary_component"] == "Valve Piece"
    assert result["decision"] == "IDENTIFIED"

def test_crin_o_ring_non_metallic_detection():
    """High carbon/fluorine/oxygen with minimal iron must trigger polymer/O-Ring detection."""
    oring_spec = {
        "C": 58.0,
        "O": 18.0,
        "F": 21.0,
        "Fe": 0.5
    }
    result = predict_crin_spectrum(oring_spec)
    assert result["component_id"] == "O_RING"
    assert result["decision_code"].lower() == "non_metallic"

def test_crin_magnet_sleeve_identification_and_ambiguity():
    """16MnCrS5 composition must identify Injector Body (approved CRIN-F4 reordering, task 8.6) and flag ambiguity."""
    case_hardening_spec = {
        "Fe": 93.5,
        "Cr": 1.08,
        "Mn": 0.88,
        "Mo": 0.22,
        "Si": 0.35,
        "S": 0.04
    }
    result = predict_crin_spectrum(case_hardening_spec)
    assert result["component_id"] == "INJECTOR_BODY"
    assert result["primary_component"] == "Injector Body"
    assert result["is_ambiguous"] is True

@pytest.mark.django_db(databases=['default', 'crin'])
def test_crin_database_isolation():
    """CRIN analysis must write exclusively to crin_lab.db and leave spectral_lab.db untouched."""
    cri_count_before = AnalysisHistory.objects.using("default").count()
    crin_count_before = CRINAnalysisHistory.objects.using("crin").count()

    sample_spectrum = [{"values": {"Fe": 93.0, "Cr": 1.1, "Mn": 0.9}}]
    case_info = {"case_reference": "TEST-ISOLATION-001", "particle_location": "NB Seat"}

    pred = run_crin_prediction(sample_spectrum, case_info=case_info)
    assert pred["id"] is not None

    # CRIN database must have incremented by 1
    crin_count_after = CRINAnalysisHistory.objects.using("crin").count()
    assert crin_count_after == crin_count_before + 1

    # CRI database must remain strictly unchanged!
    cri_count_after = AnalysisHistory.objects.using("default").count()
    assert cri_count_after == cri_count_before


def test_crin_knowledge_view_and_api():
    """Test CRIN Knowledge view renders successfully with families and components."""
    from django.test import Client
    client = Client()
    response = client.get('/crin/knowledge/')
    assert response.status_code == 200
    assert 'CRIN Knowledge Base' in response.content.decode()
    assert 'Material Families' in response.content.decode()
    assert 'Injector Components' in response.content.decode()

    # Test Families API
    api_resp = client.get('/api/crin/families')
    assert api_resp.status_code == 200
    data = api_resp.json()
    assert data['status'] == 'ok'
    assert data['total_families'] >= 13
    assert any(f['family_id'] == 'CRIN-F2' for f in data['families'])

    # Test single family API
    f2_resp = client.get('/api/crin/families/CRIN-F2')
    assert f2_resp.status_code == 200
    f2_data = f2_resp.json()
    assert f2_data['status'] == 'ok'
    assert f2_data['family']['label'] == 'Low-Alloy Cr Bearing Steel'




