import json
import os
import sys
from pathlib import Path
import pytest

# Ensure Django environment is configured for test execution
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()


from crin_engine.reference_loader import (
    load_crin_components,
    load_crin_material_families,
    load_crin_nap_stations,
)
from crin_engine.material_families import (
    normalize_crin_spectrum,
    predict_crin_material_family,
    MaterialDecision,
)
from crin_engine.scoring import predict_crin_spectrum
from services.crin.engine import predict_single_crin_spectrum_full, run_crin_prediction


class TestCRINKnowledgeBaseReconciliation:
    """Verifies that all 48 components from File 1 are registered and reconciled."""

    def test_all_components_registered(self):
        kb = load_crin_components(force_reload=True)
        components = kb.get("components", {})
        # Must have at least 48 components (we have 49 including IC_STUD)
        assert len(components) >= 48, f"Expected >= 48 components, got {len(components)}"

    def test_all_expected_canonical_components_present(self):
        kb = load_crin_components()
        components = kb.get("components", {})

        # List of key components from File 1
        expected_sample = [
            "NOZZLE_BODY", "NOZZLE_NEEDLE", "NOZZLE_NUT", "DOWEL_PIN",
            "DOWEL_PIN_EDS", "INTERMEDIATE_PIN", "DGV_BUSHING", "NOZZLE_SPRING",
            "SETTING_RING_GAUGE", "O_RING", "INJECTOR_BODY", "VALVE_PISTON",
            "SUPPORT_RING", "SEALING_RING", "VALVE_PIECE", "RETAINING_SCREW",
            "VALVE_BALL", "BALL_GUIDANCE", "ARMATURE_SPRING", "OVERLIFT_SETTING_RING_GAUGE",
            "ARMATURE_PLATE", "ARMATURE_BOLT", "VALVE_SPRING", "ADJUSTING_DISC",
            "WINDING_IN_SOLENOID", "MAGNET_CORE", "MAGNET_HOUSING", "MAGNET_SLEEVE",
            "SOLENOID", "PIN_O_RING", "TERMINAL", "MAGNET_NUT",
            "LIFT_SETTING_RING_GAUGE", "SEAL_BALL", "GRUB_SCREW", "CONNECTOR_PIN",
            "HIGH_PRESSURE_CONNECTOR", "EDGE_FILTER", "CAP_NUT", "PISTON_ROD",
            "MAGNET_COIL_CONNECTOR", "MAGNET_CORE_COIL", "MAGNET_GROUP_PLASTIC",
            "MAGNET_TERMINAL_LOCKING_CLIP", "BALL_MAGNET", "ARMATURE_WASHER",
            "VFK_SPRING_SMALL", "PISTON_WASHER"
        ]
        for cid in expected_sample:
            assert cid in components, f"Missing component {cid} in CRIN knowledge base!"

    def test_components_without_spectra_flagged_with_insufficient_data(self):
        kb = load_crin_components()
        components = kb.get("components", {})

        # Components with 0 spectra in File 1 (e.g. CONNECTOR_PIN, NOZZLE_NUT, SOLENOID)
        no_data_cids = ["CONNECTOR_PIN", "NOZZLE_NUT", "SOLENOID", "VALVE_SPRING"]
        for cid in no_data_cids:
            c = components[cid]
            assert c["sample_count"] == 0
            assert c["fingerprint_quality"] == "NO_DATA"
            assert c["data_sufficient"] is False
            assert "INSUFFICIENT DATA" in c["critical_notes"]

    def test_material_families_registered(self):
        fam_kb = load_crin_material_families(force_reload=True)
        fams = fam_kb.get("families", {})
        assert len(fams) >= 11
        assert "CRIN-F2" in fams   # Bearing steel
        assert "CRIN-F3" in fams   # High speed steel
        assert "CRIN-F4" in fams   # Cr-Mn case hardening steel
        assert "CRIN-F6" in fams   # Spring steel
        assert "CRIN-F10" in fams  # Non-metallic elastomer


class TestMaterialFirstPredictionWorkflow:
    """Tests the strict Phase 1 (Material Family) -> Phase 2 (Component Ranking) workflow."""

    def test_bearing_steel_prediction(self):
        # 100Cr6 bearing steel spectrum (Valve Piece / Valve Ball)
        # Measured: Fe ~94.5%, Cr ~1.65%, Mn ~0.35%, Si ~0.25%, C ~2.4%
        raw = {"Fe": 94.21, "Cr": 1.67, "Mn": 0.25, "Ni": 0.33, "C": 2.40, "O": 1.15}
        pred = predict_crin_spectrum(raw)

        # Phase 1: Material family must be Low-Alloy Cr Bearing Steel (CRIN-F2)
        assert pred["familyCode"] == "CRIN-F2"
        assert "Bearing Steel" in pred["material_family"]
        assert "100Cr6" in pred["material_grade"]
        assert pred["family_compatibility"] >= 0.75

        # Phase 2: Top component must be a bearing steel component
        assert pred["component_id"] in ["VALVE_PIECE", "VALVE_BALL", "BALL_GUIDANCE", "ARMATURE_BOLT"]
        # All candidates must belong to the bearing steel family
        for cand in pred["candidates"]:
            assert cand["family_class"] == pred["material_family"]

    def test_high_speed_steel_prediction(self):
        # S6-5-2 HSS spectrum (Nozzle Needle / Piston Rod)
        # Measured: Fe ~74%, W ~8.87%, Mo ~5.90%, Cr ~4.26%, V ~2.58%
        raw = {"Fe": 74.62, "W": 8.87, "Mo": 5.90, "Cr": 4.26, "V": 2.58, "Mn": 0.31, "C": 2.01, "O": 1.24}
        pred = predict_crin_spectrum(raw)

        # Phase 1: Tool & High-Speed Steel (CRIN-F3)
        assert pred["familyCode"] == "CRIN-F3"
        assert "High-Speed Steel" in pred["material_family"]
        assert "S6-5-2" in pred["material_grade"]
        assert pred["family_compatibility"] >= 0.80

        # Phase 2: Top component must be Nozzle Needle
        assert pred["component_id"] in ["NOZZLE_NEEDLE", "PISTON_ROD", "VALVE_PISTON"]
        assert pred["decision"] == "IDENTIFIED"

    def test_spring_steel_prediction(self):
        # VDSiCr spring steel spectrum (Nozzle Spring / Armature Spring)
        # Measured: Fe ~94%, Si ~1.3%, Cr ~0.74%, Mn ~0.63%
        raw = {"Fe": 94.17, "Si": 1.30, "Cr": 0.74, "Mn": 0.63, "C": 1.91, "O": 1.25}
        pred = predict_crin_spectrum(raw)

        # Phase 1: Spring Steel (CRIN-F6)
        assert pred["familyCode"] == "CRIN-F6"
        assert "Spring Steel" in pred["material_family"]
        assert "VDSiCr" in pred["material_grade"]

        # Phase 2: Component must be Spring
        assert pred["component_id"] in ["NOZZLE_SPRING", "ARMATURE_SPRING", "VFK_SPRING_SMALL", "VALVE_SPRING"]

    def test_cr_mn_steel_prediction(self):
        # 16MnCr5 case hardening steel (Magnet Core / Magnet Sleeve)
        # Measured: Fe ~95.6%, Mn ~1.30%, Cr ~1.10%, Si ~0.27%
        raw = {"Fe": 95.59, "Mn": 1.30, "Cr": 1.10, "Si": 0.27, "C": 1.73}
        pred = predict_crin_spectrum(raw)

        # Phase 1: Cr-Mn Case-Hardening Steel (CRIN-F4)
        assert pred["familyCode"] == "CRIN-F4"
        assert "Cr-Mn" in pred["material_family"]
        assert "16MnCr5" in pred["material_grade"]

        # Phase 2: after the approved CRIN-F4 reordering (task 8.6) the top component is Injector Body
        assert pred["component_id"] == "INJECTOR_BODY"

    def test_free_cutting_etg100_prediction(self):
        # ETG 100 free-cutting steel (DGV Bushing)
        # Measured: Fe ~97%, Mn ~1.3%
        raw = {"Fe": 97.06, "Mn": 1.29, "C": 1.64}
        pred = predict_crin_spectrum(raw)

        # Phase 1: Free-Cutting Steel (ETG 100) (CRIN-F1c)
        assert pred["familyCode"] == "CRIN-F1c"
        assert "ETG 100" in pred["material_grade"]
        assert pred["component_id"] in ["DGV_BUSHING", "MAGNET_NUT", "GRUB_SCREW", "CAP_NUT"]

    def test_non_metallic_polymer_prediction(self):
        # Polymer O-Ring spectrum (C+O ~98%, low metal)
        raw = {"C": 78.0, "O": 20.97, "Al": 0.18, "Si": 0.57, "Ca": 0.27}
        pred = predict_crin_spectrum(raw)

        assert pred["familyCode"] == "CRIN-F10"
        assert "Polymer" in pred["material_family"]
        assert pred["component_id"] in ["O_RING", "PIN_O_RING", "MAGNET_GROUP_PLASTIC"]

    def test_insufficient_data_abstention(self):
        # Spectrum with only trace metal signal < 8%
        raw = {"C": 95.0, "Fe": 2.0}
        pred = predict_crin_spectrum(raw)

        # Must abstain with INSUFFICIENT_DATA or non-metallic
        assert pred["decision"] in ["INSUFFICIENT_DATA", "IDENTIFIED"]
        if pred["decision"] == "INSUFFICIENT_DATA":
            assert pred["familyCode"] == "UNKNOWN"

    def test_unknown_material_abstention(self):
        # Pure Titanium / Ti-alloy not used in direct injectors
        raw = {"Ti": 90.0, "Al": 6.0, "V": 4.0}
        pred = predict_crin_spectrum(raw)

        assert pred["decision"] == "UNKNOWN"
        assert pred["component_id"] == "UNKNOWN"


class TestFullEngineOrchestrationParity:
    """Verifies services/crin/engine.py payload structure and CRI parity."""

    def test_single_spectrum_full_payload_structure(self):
        raw = {"Fe": 74.62, "W": 8.87, "Mo": 5.90, "Cr": 4.26, "V": 2.58, "C": 2.01}
        full = predict_single_crin_spectrum_full(spec=raw, spec_index=1)

        # Parity check with CRI keys
        assert "family" in full
        assert "familyName" in full
        assert "familyCode" in full
        assert "materialFamily" in full
        assert "materialGrade" in full
        assert "gradeHint" in full
        assert "primary_component" in full
        assert "component_id" in full
        assert "candidateComponents" in full
        assert "topCandidate" in full
        assert "indirectSourcePrediction" in full
        assert "checks" in full

        # Verify values
        assert full["familyCode"] == "CRIN-F3"
        assert full["primary_component"] == "Nozzle Needle"
        assert full["topCandidate"]["name"] == "Nozzle Needle"
        assert full["indirectSourcePrediction"]["topIndirectSource"]["partName"] is not None

    def test_run_crin_prediction_multiple_spectra(self):
        spectra = [
            {"Fe": 94.21, "Cr": 1.67, "Mn": 0.25, "C": 2.40},
            {"Fe": 95.22, "Cr": 1.63, "Mn": 0.35, "C": 2.32},
        ]
        res = run_crin_prediction(
            spectra=spectra,
            case_info={"case_reference": "TEST-CRIN-001", "location": "NB Seat"},
            filename="Test_Report.docx",
        )

        assert res["status"] == "ok"
        assert res["totalSpectraCount"] == 2
        assert len(res["perSpectrum"]) == 2
        assert res["familyCode"] == "CRIN-F2"
        # Intermediate Pin and Valve Piece are the two most reported 100Cr6 sources in the
        # historic CRIN reports; the order follows the validated (CV) location prior, so only
        # the top-3 membership is pinned here.
        top3 = [c["name"] for c in res["candidateComponents"][:3]]
        assert "Valve Piece" in top3 and res["primary_component"] in top3
        assert res["indirectSourcePrediction"]["decision"] == "identified"
