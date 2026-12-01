"""Batch workbook (training/run_historic_batch.py) and its download endpoints."""
import json
from pathlib import Path

import pytest

from training import run_historic_batch as B

SHEETS = ["Summary", "Particles", "Family_Metrics", "Component_Metrics", "Rule_Validation", "Confusion", "Excluded_Flagged"]


def _fake_recs(ws):
    site = {"report_id": "CRIN.I.24-01", "file": "CRIN/0 Km/x.docx", "location": "Z_HOLE", "n_spectra": "2",
            "chemistry_raw": "Cr-Mn steel", "family_code": "CRIN-F4", "components": "INJECTOR_BODY|MAGNET_CORE"}
    return [{"workspace": ws, "site": dict(site, report_id=f"CRIN.I.24-0{i}"), "key": f"k{i}", "fold": i % 2,
             "truth_family": "CRIN-F4", "truth_components": ["INJECTOR_BODY", "MAGNET_CORE"],
             "pred_family": "CRIN-F4" if i else "ABSTAIN", "pred_components": ["INJECTOR_BODY", "MAGNET_SLEEVE", "MAGNET_CORE"],
             "decision": "identified", "confidence": 0.8} for i in range(1, 6)]


def test_workbook_sheets_types_and_only_eds_reports(tmp_path, monkeypatch):
    from openpyxl import load_workbook

    monkeypatch.setattr(B, "crin_records", lambda folds, params=None: _fake_recs("crin"))
    monkeypatch.setattr(B, "cri_records", lambda folds: _fake_recs("cri"))
    res = B.build_workbook(["cri", "crin"], 2, tmp_path)
    wb = load_workbook(res["latest"])
    assert wb.sheetnames == SHEETS
    ws = wb["Particles"]
    header = [c.value for c in ws[1]]
    assert header == B.PARTICLE_COLS
    row = {h: v for h, v in zip(header, [c.value for c in ws[2]])}
    assert isinstance(row["family_correct"], bool) and isinstance(row["n_spectra"], int) and isinstance(row["predicted_confidence"], float)
    assert all("FTIR" not in str(r[header.index("source_file")]).upper() for r in ws.iter_rows(min_row=2, values_only=True))
    assert ws.freeze_panes == "A2" and ws.auto_filter.ref
    summ = {c.value: i for i, c in enumerate(wb["Summary"][1])}
    assert {r[0].value for r in wb["Summary"].iter_rows(min_row=2)} == {"cri", "crin"}
    assert isinstance(wb["Summary"].cell(2, summ["family_acc"] + 1).value, (int, float))  # xlsx stores 1.0 as 1
    assert any(r[0].value == "cri" and r[summ["data_status"]].value in ("partial", "complete") for r in wb["Summary"].iter_rows(min_row=2))


def test_non_eds_report_input_is_rejected(tmp_path, monkeypatch):
    recs = _fake_recs("crin")
    recs[0]["site"]["file"] = "CRIN/FTIR report.docx"
    monkeypatch.setattr(B, "crin_records", lambda folds, params=None: recs)
    with pytest.raises(RuntimeError, match="non-EDS"):
        B.build_workbook(["crin"], 2, tmp_path)


def test_download_endpoints(tmp_path, monkeypatch):
    from django.test import Client
    import apps.rules.views as V

    monkeypatch.setattr(V, "_batch_paths", lambda: (tmp_path, tmp_path / "historic_batch_latest.xlsx", tmp_path / ".batch.lock"))
    c = Client()
    r = c.get("/api/crin/batch-report/latest")
    assert r.status_code == 404 and "run_historic_batch" in r.json()["how"]
    (tmp_path / "historic_batch_latest.xlsx").write_bytes(b"PK\x03\x04xlsx")
    r = c.get("/api/crin/batch-report/latest")
    assert r.status_code == 200 and "spreadsheetml" in r["Content-Type"]
    assert c.get("/api/batch-report/latest").status_code == 200
    (tmp_path / ".batch.lock").write_text("1")
    assert Client().post("/api/batch-report/run").status_code == 409
    assert Client(enforce_csrf_checks=False).get("/api/batch-report/run").status_code == 405
