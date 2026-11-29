"""Tests for `data_prep/phase1_prepare.py --repair-shift` (R-8)."""
from __future__ import annotations

import json

import pandas as pd
import pytest

from data_prep import phase1_prepare as p1

ELEMENTS = ["In", "C", "O", "Mn", "Fe"]
META = ["source_file", "chemistry", "spectrum_no", "m3", "m4", "m5", "m6", "m7", "m8"]


@pytest.fixture()
def workbook(tmp_path):
    report = pd.DataFrame([{
        "source_file": "a.docx", "site_index": "1", "report_date": "2024", "location": "x",
        "surface_coating": "nil", "chemistry": "Fe", "spectrum_count": "2",
        "Extracted_Spectrum_Count": "2", "Probable_Internal_Source": "IC Stud",
    }])
    rows = [  # row 0 is shifted (CRI.Z. 25-09), row 1 is aligned
        ["a.docx", "Fe", "1", "", "", "", "", "", "", "2.27", "1.22", "1.16", "95.36", "100.0"],
        ["a.docx", "Fe", "2", "", "", "", "", "", "", None, "5.0", "5.0", None, "90.0"],
    ]
    spectra = pd.DataFrame(rows, columns=META + ["In", "C", "O", "Mn", "Fe"])
    path = tmp_path / "wb.xlsx"
    with pd.ExcelWriter(path) as xw:
        report.to_excel(xw, sheet_name="Report_Particle_Dataset", index=False)
        spectra.to_excel(xw, sheet_name="EDS_Spectra", index=False)
    return path


def _run(workbook, out, *flags):
    p1.main([str(workbook), "--out", str(out), *flags])


def test_default_output_has_no_repair_file_and_is_unchanged_by_flag(workbook, tmp_path):
    base, rep = tmp_path / "base", tmp_path / "rep"
    _run(workbook, base)
    _run(workbook, rep, "--repair-shift")
    assert not (base / "spectrum_repaired.csv").exists()
    assert (rep / "spectrum_repaired.csv").exists()
    for f in sorted(base.iterdir()):
        assert f.read_bytes() == (rep / f.name).read_bytes(), f.name


def test_repair_shift_repairs_shifted_row_and_keeps_aligned_row(workbook, tmp_path):
    out = tmp_path / "out"
    _run(workbook, out, "--repair-shift")
    df = pd.read_csv(out / "spectrum_repaired.csv", keep_default_na=False)
    shifted, aligned = df.iloc[0], df.iloc[1]
    assert shifted.outcome == "repaired:column_shift"
    assert json.loads(shifted.repaired_values) == pytest.approx({"C": 2.27, "O": 1.22, "Mn": 1.16, "Fe": 95.36})
    assert aligned.outcome == "kept"
    assert json.loads(aligned.repaired_values) == pytest.approx({"C": 5.0, "O": 5.0, "Fe": 90.0})
