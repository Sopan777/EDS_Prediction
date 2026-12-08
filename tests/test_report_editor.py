"""Report editor: write reviewed predictions into the uploaded Word report (synthetic reports only)."""
import io
import json

import docx
import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from services.eds.crin_report_parser import parse_report, particle_detail_tables
from services.eds.report_writer import read_detail_table, write_report


def details_of(data: bytes):
    """Field values of every "Particle Details" table, by particle key."""
    body = docx.Document(io.BytesIO(data)).element.body
    return {k: read_detail_table(t) for k, t in particle_detail_tables(body).items()}

DETAILS = [("Particle Details", ""), ("Length in µm", "410"), ("Chemistry", "??"), ("Surfacing coating", "Nil"),
           ("Probable Injector material source", "??"), ("Probable Indirect material source", ""),
           ("Probable source from pump", "??"), ("Probable external material source", "--"), ("Remarks", "")]


def synthetic_report(particles=2, with_details=True, chemistry=None) -> bytes:
    """A small analyst report: per particle a "Particle Details" table (optional) followed by its spectrum table."""
    d = docx.Document()
    hdr = d.add_table(rows=2, cols=2)
    hdr.cell(0, 0).text, hdr.cell(0, 1).text = "Report No", "TEST-001"
    hdr.cell(1, 0).text, hdr.cell(1, 1).text = "Location of particle", "IC Stud"
    for n in range(1, particles + 1):
        if with_details:
            det = d.add_table(rows=len(DETAILS), cols=2)
            for r, (a, b) in enumerate(DETAILS):
                det.cell(r, 0).text = a
                det.cell(r, 1).text = (chemistry if a == "Chemistry" and chemistry else b)
        d.add_paragraph(f"Spectra of particle {n}")
        t = d.add_table(rows=3, cols=5)
        for i, v in enumerate(["Spectrum", "C", "Mn", "Fe", "Si"]):
            t.cell(0, i).text = v
        for r, vals in enumerate([["Spectrum 1", "4.1", "1.50", "94.1", "0.30"], ["Spectrum 2", "3.9", "1.55", "94.2", "0.31"]], start=1):
            for i, v in enumerate(vals):
                t.cell(r, i).text = v
        d.add_page_break()
    out = io.BytesIO()
    d.save(out)
    return out.getvalue()


FIELDS = {"chemistry": "1.5 Mn steel", "surface_coating": "Nil", "injector_source": ["DGV Bushing", "Magnet Nut"],
          "indirect_source": "Station 20.1", "pump_source": "--", "external_source": ["High Pressure Pipe (HPP)", "HPP Sleeve"],
          "remarks": "Reviewed"}


def test_writer_fills_each_particle_details_table_and_adds_the_note():
    data = synthetic_report()
    out = write_report("r.docx", data, [{"key": 1, "label": "Particle 1", "fields": FIELDS},
                                        {"key": 2, "label": "Particle 2", "fields": {**FIELDS, "chemistry": "Cr-Mn steel"}}],
                       "A. Reviewer", "cri")
    rep = parse_report(io.BytesIO(out))
    labels = details_of(out)
    assert labels[1]["chemistry"] == "1.5 Mn steel" and labels[2]["chemistry"] == "Cr-Mn steel"
    assert labels[1]["injector_source"] == "DGV Bushing, Magnet Nut"
    assert labels[1]["external_source"] == "High Pressure Pipe (HPP), HPP Sleeve"
    assert labels[1]["indirect_source"] == "Station 20.1" and labels[1]["remarks"] == "Reviewed"
    doc = docx.Document(io.BytesIO(out))
    assert "reviewed by A. Reviewer" in doc.paragraphs[-1].text and "Dhatu Bodh EDAX (CRI)" in doc.paragraphs[-1].text
    assert len(doc.tables) == len(docx.Document(io.BytesIO(data)).tables)  # no summary table needed
    # the spectrum tables are untouched
    assert [s["values"] for s in rep["particles"][0]["spectra"]] == [s["values"] for s in parse_report(io.BytesIO(data))["particles"][0]["spectra"]]


def test_particles_without_a_details_table_go_to_one_summary_table():
    out = write_report("r.docx", synthetic_report(with_details=False),
                       [{"key": None, "label": "Particle 1", "fields": FIELDS},
                        {"key": None, "label": "Particle 2", "fields": {**FIELDS, "chemistry": "Iron"}}], "", "crin")
    doc = docx.Document(io.BytesIO(out))
    summary = doc.tables[-1]
    assert summary.rows[0].cells[0].text == "EDAX prediction summary"
    assert summary.rows[1].cells[0].text == "Particle" and summary.rows[1].cells[1].text == "Chemistry"
    assert [r.cells[0].text for r in summary.rows[2:]] == ["Particle 1", "Particle 2"]
    assert summary.rows[3].cells[1].text == "Iron"
    # re-uploading the downloaded file: the summary is not mistaken for an analyst table
    assert details_of(out) == {}
    assert "reviewed by not stated" in doc.paragraphs[-1].text


def _upload_and_predict(client, url, data, name="synthetic report.docx"):
    r = client.post(url, {"file": SimpleUploadedFile(name, data)})
    assert r.status_code == 200, r.content
    return r.json()


@pytest.mark.parametrize("ws, analyze, prefill, download", [
    ("cri", "/api/analyze", "/api/report-editor/prefill", "/api/report-editor/download"),
    ("crin", "/api/crin/analyze", "/api/crin/report-editor/prefill", "/api/crin/report-editor/download"),
])
def test_upload_edit_and_download_round_trip(settings, tmp_path, ws, analyze, prefill, download):
    settings.MEDIA_ROOT = tmp_path
    c = Client(enforce_csrf_checks=False)
    result = _upload_and_predict(c, analyze, synthetic_report(chemistry="Plain C steel"))
    assert result["reportSource"] == {"available": True, "filename": "synthetic report.docx",
                                      "storedId": result["analysisId"]}
    form = c.post(prefill, data=json.dumps({"analysisId": result["analysisId"], "result": result}),
                  content_type="application/json").json()
    assert [p["key"] for p in form["particles"]] == [1, 2]
    p1 = form["particles"][0]["fields"]
    # Predictions are applied by default; the report text stays available to cancel.
    assert p1["chemistry"]["original"] == "Plain C steel"
    assert p1["chemistry"]["origin"] == "prediction" and p1["chemistry"]["changed"] is True
    assert p1["chemistry"]["value"] != "Plain C steel"
    assert p1["injector_source"]["origin"] == "prediction" and p1["injector_source"]["value"]
    assert p1["external_source"]["origin"] == "prediction" and p1["external_source"]["value"]
    assert form["options"]["components"] and form["options"]["externalSources"]
    edits = [{"key": p["key"], "label": p["label"], "fields": {k: v["value"] for k, v in p["fields"].items()}}
             for p in form["particles"]]
    edits[0]["fields"]["injector_source"] = ["Added Part"] + edits[0]["fields"]["injector_source"][1:]
    r = c.post(download, data=json.dumps({"analysisId": result["analysisId"], "reviewer": "Test", "particles": edits}),
               content_type="application/json")
    assert r.status_code == 200 and r["Content-Disposition"].endswith('EDAX predictions.docx"')
    back = details_of(r.content)
    assert back[1]["injector_source"].startswith("Added Part")
    assert back[1]["chemistry"] == form["particles"][0]["fields"]["chemistry"]["value"] != "Plain C steel"

    # Cancelling every change (sending the original values) leaves the cell as written.
    cancelled = [{"key": p["key"], "label": p["label"],
                  "fields": {k: v["original"] for k, v in p["fields"].items()}} for p in form["particles"]]
    r2 = c.post(download, data=json.dumps({"analysisId": result["analysisId"], "reviewer": "Test",
                                           "particles": cancelled}), content_type="application/json")
    assert details_of(r2.content)[1]["chemistry"] == "Plain C steel"


def test_prefill_uses_the_stored_id_after_a_re_predict(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    c = Client(enforce_csrf_checks=False)
    result = _upload_and_predict(c, "/api/analyze", synthetic_report(chemistry="Plain C steel"))
    again = dict(result, analysisId="new-id-after-repredict")
    again["reportSource"] = dict(result["reportSource"])
    r = c.post("/api/report-editor/prefill", data=json.dumps({"result": again}),
               content_type="application/json")
    assert r.status_code == 200 and r.json()["particles"]


def test_editor_asks_for_the_report_when_it_is_not_stored(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    c = Client()
    r = c.post("/api/report-editor/prefill", data=json.dumps({"analysisId": "hist-123-abc", "result": {}}),
               content_type="application/json")
    assert r.status_code == 404 and r.json()["needsUpload"] is True
    up = SimpleUploadedFile("again.docx", synthetic_report(particles=1))
    r = c.post("/api/report-editor/prefill", {"payload": json.dumps({"analysisId": "hist-123-abc", "result": {}}), "file": up})
    assert r.status_code == 200 and r.json()["filename"] == "again.docx"
    assert c.post("/api/report-editor/prefill", data=json.dumps({"analysisId": "../../etc", "result": {}}),
                  content_type="application/json").status_code == 400
    # wrong workspace: a CRI report is not served to the CRIN editor
    assert c.post("/api/crin/report-editor/download", data=json.dumps({"analysisId": "hist-123-abc", "particles": [{}]}),
                  content_type="application/json").status_code == 404


def test_editor_endpoints_require_csrf_and_post(settings, tmp_path):
    settings.MEDIA_ROOT = tmp_path
    c = Client(enforce_csrf_checks=True)
    assert c.post("/api/report-editor/download", data="{}", content_type="application/json").status_code == 403
    assert Client().get("/api/report-editor/download").status_code == 405


def test_editor_pages_load(client):
    for url in ("/analyzer/report-editor/", "/crin/report-editor/"):
        r = client.get(url)
        assert r.status_code == 200 and b"report-editor-root" in r.content and b"csrftoken" in r.cookies.output().encode()


def test_list_fields_offer_every_candidate_and_select_the_best_three():
    """Up to 6 candidates per list field, best first, with the Results-page score; the best 3 are the
    prediction. Unsupported components and external sources that round to 0% are left out."""
    from services.reports.editor import _entry, _predicted
    comps = [{"name": f"Part {i}", "confidence": 60 - 10 * i, "compatibility": 0.5, "share": 0.1} for i in range(1, 8)]
    comps.insert(2, {"name": "No support", "share": 0.0, "compatibility": 0.0})
    comps.append({"name": "Part 1", "confidence": 1})  # duplicate name
    srcs = [{"name": "High Pressure Pipe (HPP)", "share": 0.58}, {"name": "HPP Sleeve", "share": 0.2},
            {"name": "Inlet Connector", "share": 0.004}, {"name": "Jigs, Fixtures, Tables & Tools", "share": 0.03},
            {"name": "Cotton, Tissue, Filter Paper & Threads", "share": 0.02}]
    pred = _predicted({"candidateComponents": comps, "externalSourcePrediction": {"sources": srcs}}, {})
    assert pred["injector_source"] == ["Part 1", "Part 2", "Part 3"]
    cands = pred["_candidates"]["injector_source"]
    assert [c["name"] for c in cands] == [f"Part {i}" for i in range(1, 7)]
    assert cands[0]["pct"] == 50 and cands[5]["pct"] == 0
    ext = pred["_candidates"]["external_source"]
    assert [s["name"] for s in ext] == ["High Pressure Pipe (HPP)", "HPP Sleeve", "Jigs, Fixtures, Tables & Tools",
                                        "Cotton, Tissue, Filter Paper & Threads"]
    assert [s["pct"] for s in ext] == [58, 20, 3, 2]
    assert pred["external_source"] == ["High Pressure Pipe (HPP)", "HPP Sleeve", "Jigs, Fixtures, Tables & Tools"]
    fields = _entry(1, "Particle 1", "identified", pred, {}, True)["fields"]
    assert fields["injector_source"]["value"] == ["Part 1", "Part 2", "Part 3"]
    assert len(fields["injector_source"]["candidates"]) == 6 and len(fields["external_source"]["candidates"]) == 4
    assert "candidates" not in fields["chemistry"]
    assert cands[0]["kind"] == "match" and ext[0]["kind"] == "share"
    # CRI particle candidates carry only the historic share: shown as a share, never as a 0% match
    shares = _predicted({"candidateComponents": [{"name": "Magnet Nut", "share": 0.35}, {"name": "NR Nut", "share": 0.143}]}, {})
    assert shares["_candidates"]["injector_source"] == [{"name": "Magnet Nut", "pct": 35, "kind": "share"},
                                                        {"name": "NR Nut", "pct": 14, "kind": "share"}]


def test_external_material_has_nil_injector_source_and_no_candidates():
    from services.reports.editor import _predicted
    pred = _predicted({"isExternal": True, "candidateComponents": [{"name": "Magnet Nut", "confidence": 40}]}, {})
    assert pred["injector_source"] == ["Nil"] and pred["_candidates"]["injector_source"] == []
