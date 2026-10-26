"""
tests/test_docx_extraction.py
==============================
Tests native extraction and end-to-end prediction of new-format Word (.docx)
investigation reports with nested layout tables.
"""

import os
from pathlib import Path
import django
import pytest

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile
from services.eds.extractor import extract_all_spectra_from_file

DOCX_DIR = Path(__file__).resolve().parent.parent / "data" / "reports"
DOCX_DIR_ALT = Path(__file__).resolve().parent.parent
FILE_IC_STUD = DOCX_DIR / "0Km CRI.I. 26-189 Particle In IC Stud (TML) .....08.docx"
if not FILE_IC_STUD.exists():
    FILE_IC_STUD = DOCX_DIR_ALT / "0Km CRI.I. 26-189 Particle In IC Stud (TML) .....08.docx"

FILE_NB_SEAT = DOCX_DIR / "0Km CRI.I. 26-96 Particles In NB Seat Area 3252 (TCL) ...... 17.docx"
if not FILE_NB_SEAT.exists():
    FILE_NB_SEAT = DOCX_DIR_ALT / "0Km CRI.I. 26-96 Particles In NB Seat Area 3252 (TCL) ...... 17.docx"


def test_docx_extraction_ic_stud():
    """Verify extraction of 5 spectra across 2 particles from IC Stud report."""
    assert FILE_IC_STUD.exists(), f"Missing test report: {FILE_IC_STUD}"
    file_bytes = FILE_IC_STUD.read_bytes()

    spectra, elements, metadata = extract_all_spectra_from_file(file_bytes, FILE_IC_STUD.name)

    assert len(spectra) == 5, f"Expected 5 spectra, got {len(spectra)}"
    assert metadata["tables_count"] == 2, f"Expected 2 tables, got {metadata['tables_count']}"
    assert len(metadata["spectra_details"]) == 5

    # Check elemental coverage
    expected_elements = {"C", "Fe", "Mn", "Si", "Al", "Zn", "O", "P", "S", "Ca", "Na"}
    assert expected_elements.issubset(set(elements))

    # Check report metadata
    rep_meta = metadata["report_metadata"]
    assert "CRI.I. 26-189" in rep_meta.get("complaint_no", "")
    assert rep_meta.get("customer") == "TML"
    assert "IC Stud" in metadata.get("location", "")

    # Check particle details
    first_detail = metadata["spectra_details"][0]
    assert first_detail["site_name"] == "Particle #1"
    assert "1.5 Mn Steel" in first_detail["chemistry"]
    assert first_detail["length_um"] == "410"
    assert first_detail["width_um"] == "85"


def test_docx_extraction_nb_seat():
    """Verify extraction of 19 spectra across 8 particles from NB Seat Area report."""
    assert FILE_NB_SEAT.exists(), f"Missing test report: {FILE_NB_SEAT}"
    file_bytes = FILE_NB_SEAT.read_bytes()

    spectra, elements, metadata = extract_all_spectra_from_file(file_bytes, FILE_NB_SEAT.name)

    assert len(spectra) == 19, f"Expected 19 spectra, got {len(spectra)}"
    assert metadata["tables_count"] == 8, f"Expected 8 tables, got {metadata['tables_count']}"
    assert len(metadata["spectra_details"]) == 19

    # Check elemental coverage
    expected_elements = {"C", "Fe", "Cr", "Mn", "Si", "Mo", "Al", "O", "P", "S"}
    assert expected_elements.issubset(set(elements))

    # Check report metadata
    rep_meta = metadata["report_metadata"]
    assert "CRIN.I. 26-96" in rep_meta.get("complaint_no", "")
    assert rep_meta.get("customer") == "TCL"

    # Check particle details
    first_detail = metadata["spectra_details"][0]
    assert first_detail["site_name"] == "Particle #1"
    assert "Cr" in first_detail["chemistry"] and "Mn" in first_detail["chemistry"]
    assert first_detail["length_um"] == "1900"
    assert first_detail["width_um"] == "475"


def test_api_extract_endpoints_with_docx():
    """Verify both CRI (/api/extract) and CRIN (/api/crin/extract) API endpoints with DOCX files."""
    c = Client()
    file_bytes = FILE_IC_STUD.read_bytes()

    # 1. CRI /api/extract
    upload_cri = SimpleUploadedFile(FILE_IC_STUD.name, file_bytes, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    resp_cri = c.post("/api/extract", {"file": upload_cri})
    assert resp_cri.status_code == 200, f"CRI extract failed: {resp_cri.content}"
    data_cri = resp_cri.json()
    assert data_cri.get("status") == "extracted"
    assert len(data_cri.get("spectra", [])) == 5
    assert "report_metadata" in data_cri.get("metadata", {})

    # 2. CRIN /api/crin/extract
    upload_crin = SimpleUploadedFile(FILE_IC_STUD.name, file_bytes, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    resp_crin = c.post("/api/crin/extract", {"file": upload_crin})
    assert resp_crin.status_code == 200, f"CRIN extract failed: {resp_crin.content}"
    data_crin = resp_crin.json()
    assert data_crin.get("status") == "ok"
    assert data_crin.get("spectra_count") == 5
    assert len(data_crin.get("spectra", [])) == 5


def test_api_predict_endpoints_with_docx():
    """Verify both CRI (/api/analyze) and CRIN (/api/crin/analyze) end-to-end predictions from DOCX."""
    c = Client()

    # 1. CRIN analyze on IC Stud file
    file_bytes = FILE_IC_STUD.read_bytes()
    upload_crin = SimpleUploadedFile(FILE_IC_STUD.name, file_bytes, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    resp_crin = c.post("/api/crin/analyze", {"file": upload_crin})
    assert resp_crin.status_code == 200, f"CRIN analyze failed: {resp_crin.content}"
    crin_res = resp_crin.json()
    assert len(crin_res.get("perSpectrum", [])) == 5
    # Verify DGV Bushing or high compatibility candidate identified
    top_cand = crin_res.get("topCandidate", {})
    assert top_cand.get("name") or crin_res.get("family")

    # 2. CRI analyze on NB Seat file
    file_bytes_nb = FILE_NB_SEAT.read_bytes()
    upload_cri = SimpleUploadedFile(FILE_NB_SEAT.name, file_bytes_nb, content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    resp_cri = c.post("/api/analyze", {"file": upload_cri})
    assert resp_cri.status_code == 200, f"CRI analyze failed: {resp_cri.content}"
    cri_res = resp_cri.json()
    assert len(cri_res.get("perSpectrum", [])) == 19
    assert len(cri_res.get("allSpectra", [])) == 19


def test_backend_ingestion_extractors_with_docx():
    """Verify backend/ingestion/eds_extractor, eds_geometry, and eds_pipeline handle DOCX format."""
    from backend.ingestion.eds_extractor import extract_eds_tables
    from backend.ingestion.eds_geometry import extract_tables as geometry_extract_tables
    from backend.ingestion.eds_pipeline import extract_tables as pipeline_extract_tables

    # 1. Test eds_extractor.py
    res_ext_ic = extract_eds_tables(str(FILE_IC_STUD))
    assert len(res_ext_ic["eds_tables"]) == 2
    assert res_ext_ic["spectra_count"] == 5

    res_ext_nb = extract_eds_tables(str(FILE_NB_SEAT))
    assert len(res_ext_nb["eds_tables"]) == 8
    assert res_ext_nb["spectra_count"] == 19

    # 2. Test eds_geometry.py
    res_geom_ic = geometry_extract_tables(str(FILE_IC_STUD))
    assert len(res_geom_ic["eds_tables"]) == 2

    res_geom_nb = geometry_extract_tables(str(FILE_NB_SEAT))
    assert len(res_geom_nb["eds_tables"]) == 8

    # 3. Test eds_pipeline.py
    res_pipe_ic = pipeline_extract_tables(str(FILE_IC_STUD))
    assert len(res_pipe_ic["eds_tables"]) == 2

    res_pipe_nb = pipeline_extract_tables(str(FILE_NB_SEAT))
    assert len(res_pipe_nb["eds_tables"]) == 8

