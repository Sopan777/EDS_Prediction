"""
tests/test_crin_word_extraction.py
==================================
Tests extraction and analysis of real Word (.doc) CRI/CRIN investigation reports.
"""

import os
import django
import pytest
from pathlib import Path

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')
django.setup()

from django.test import Client
from django.core.files.uploadedfile import SimpleUploadedFile


def test_crin_word_doc_extraction_and_analysis():
    c = Client()
    reports_dir = Path(__file__).resolve().parent.parent / "data" / "reports"
    test_file = reports_dir / "CRIN_23_78.doc"
    
    if not test_file.exists():
        pytest.skip("Test Word file not present in data/reports directory")

    with open(test_file, "rb") as f:
        file_bytes = f.read()

    # 1. Test extraction endpoint
    upload = SimpleUploadedFile("CRIN_23_78.doc", file_bytes, content_type="application/msword")
    resp_ext = c.post("/api/crin/extract", {"file": upload})
    assert resp_ext.status_code == 200
    ext_data = resp_ext.json()
    assert "spectra" in ext_data
    assert len(ext_data["spectra"]) == 10
    assert ext_data["metadata"]["location"] == "On Magnet Small O Ring"
    assert ext_data["metadata"]["particleGrouping"]["particles"] == 2
    assert ext_data["metadata"]["particleGrouping"]["matched"] == 10
    assert ext_data["spectra"][0]["Fe"] == pytest.approx(90.66)

    # 2. Test analysis endpoint
    upload2 = SimpleUploadedFile("CRIN_23_78.doc", file_bytes, content_type="application/msword")
    resp_an = c.post("/api/crin/analyze", {"file": upload2})
    assert resp_an.status_code == 200
    an_data = resp_an.json()
    assert an_data.get("decision") == "identified"
    # The analyst's report for CRIN.I.23-78 lists "Injector body, Magnet core,
    # Magnet housing" (Cr-Mn steel); any of the Cr-Mn steel sources is correct.
    assert an_data.get("family") in ["Injector Body", "Magnet Core", "Magnet Sleeve", "Magnet Housing"]
    assert an_data.get("familyCode") == "CRIN-F4"
    assert len(an_data.get("perSpectrum", [])) == 10


def test_non_binary_doc_returns_clear_error():
    upload = SimpleUploadedFile("not-a-word-document.doc", b"<html></html>")
    response = Client().post("/api/crin/extract", {"file": upload})
    assert response.status_code == 400
    assert "Expected a binary Word .doc report" in response.json()["error"]
