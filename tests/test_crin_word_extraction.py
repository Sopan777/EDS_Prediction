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
    assert ext_data["metadata"].get("location") == "Magnet Small O Ring"

    # 2. Test analysis endpoint
    upload2 = SimpleUploadedFile("CRIN_23_78.doc", file_bytes, content_type="application/msword")
    resp_an = c.post("/api/crin/analyze", {"file": upload2})
    assert resp_an.status_code == 200
    an_data = resp_an.json()
    assert an_data.get("decision") == "identified"
    assert an_data.get("family") in ["Magnet Core", "Magnet Sleeve"]
    assert len(an_data.get("perSpectrum", [])) == 10
