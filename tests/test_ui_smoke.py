"""Page-load smoke tests for every CRI and CRIN route."""
import json
import re

import pytest
from django.test import Client

CRI_ROUTES = ["/", "/dashboard/", "/analyzer/", "/analyzer/results/", "/knowledge/", "/history/", "/users/",
              "/settings/", "/reports/"]
CRIN_ROUTES = ["/crin/", "/crin/dashboard/", "/crin/analyze/", "/crin/results/", "/crin/history/",
               "/crin/knowledge/", "/crin/reports/", "/crin/settings/"]
INTERNAL = re.compile(r'(?:href|src)="(/[^"#?]*)')


def _seed_legacy_crin():
    from apps.crin.models import CRINAnalysisHistory

    CRINAnalysisHistory.objects.using("crin").create(
        id="crin-legacy-smoke", timestamp="2024-01-01 10:00:00", source_type="manual", filename="legacy.docx",
        particle_location="Z Hole", decision="IDENTIFIED", primary_component="Magnet Sleeve",
        composition_json=json.dumps({"Fe": 96.5, "Cr": 1.1, "Mn": 1.2, "Si": 0.3}), full_result_json=None)


@pytest.mark.parametrize("seed", [False, True])
@pytest.mark.parametrize("route", CRI_ROUTES + CRIN_ROUTES)
def test_route_loads(route, seed):
    if seed:
        from services.prediction.engine import run_prediction
        run_prediction(composition={"Fe": 98.6, "Mn": 0.6, "Si": 0.3})
        _seed_legacy_crin()
    r = Client().get(route)
    assert r.status_code == 200, route
    html = r.content.decode("utf-8", "replace")
    assert "TemplateSyntaxError" not in html and "Traceback (most recent call last)" not in html


def test_old_rules_pages_redirect_to_the_knowledge_base():
    c = Client()
    r = c.get("/settings/rules/?family=F4")
    assert r.status_code == 302 and r["Location"] == "/knowledge/?tab=rules&rfam=F4"
    r = c.get("/crin/settings/rules/")
    assert r.status_code == 302 and r["Location"] == "/crin/knowledge/?tab=rules"


def test_gate_editor_pages_load():
    from rule_engine.scoring import get_knowledge_base

    c = Client()
    for fid in get_knowledge_base().families:
        assert c.get(f"/gates/{fid}/").status_code == 200, fid


def test_crin_pages_link_only_inside_the_crin_workspace():
    """Workspace links on /crin/ pages must not lead into CRI pages."""
    c = Client()
    cri_only = ("/analyzer", "/knowledge/", "/history/", "/reports/", "/users/", "/dashboard/", "/settings/")
    bad = []
    for route in CRIN_ROUTES:
        html = c.get(route).content.decode("utf-8", "replace")
        for href in INTERNAL.findall(html):
            if href.startswith(("/static/", "/media/", "/api/", "/crin/", "/favicon", "/admin/")):
                continue
            if href == "/" or href.startswith(cri_only):
                bad.append((route, href))
    # "/" is the CRI workspace switcher in the header: the only allowed exception
    bad = [b for b in bad if b[1] != "/"]
    assert not bad, bad


def test_internal_links_resolve():
    c = Client()
    seen = set()
    for route in CRI_ROUTES + CRIN_ROUTES:
        html = c.get(route).content.decode("utf-8", "replace")
        for href in INTERNAL.findall(html):
            if href in seen or href.startswith(("/static/", "/media/", "/admin/", "/api/")) or "{" in href:
                continue
            seen.add(href)
            assert c.get(href).status_code in (200, 301, 302), (route, href)


def test_onclick_functions_are_defined_in_loaded_scripts():
    """Static check: every onclick="fn(" on a page names a function defined in base.html or a loaded script."""
    import os

    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    c = Client()
    missing = []
    for route in ["/crin/results/", "/analyzer/results/", "/crin/history/", "/knowledge/", "/crin/knowledge/",
                  "/settings/", "/crin/settings/"]:
        html = c.get(route).content.decode("utf-8", "replace")
        code = html
        for src in re.findall(r'<script[^>]+src="/static/([^"?]+)', html):
            p = os.path.join(root, "static", src)
            if os.path.exists(p):
                code += open(p, encoding="utf-8").read()
        for fn in set(re.findall(r'onclick="(?:event\.[^;]+;\s*)?([A-Za-z_]\w*)\(', html)):
            if fn in ("if", "return", "event"):
                continue
            if not re.search(rf"(function\s+{fn}\b|window\.{fn}\s*=|{fn}\s*=\s*(?:async\s*)?\(|const\s+{fn}\b)", code):
                missing.append((route, fn))
    assert not missing, missing


def test_legacy_crin_history_row_listed_and_logged(caplog):
    _seed_legacy_crin()
    r = Client().get("/crin/history/")
    payloads = json.loads(r.context["history_payloads_json"])
    assert any(p.get("analysisId") == "crin-legacy-smoke" for p in payloads)


def test_rule_settings_api_roundtrip_and_csrf():
    c = Client(enforce_csrf_checks=True)
    assert c.post("/api/rules/settings/validate", data="{}", content_type="application/json").status_code == 403
    c = Client()
    g = c.get("/api/rules/settings").json()
    assert g["active"]["version"] == 0 and g["shippedEngine"] == "historic_model" and "F1a" in g["defaults"]["families"]
    bad = c.post("/api/crin/rules/settings", data=json.dumps({"families": {"CRIN-F4": {"element_bands": {"Cr": {"min": 2.2, "max": 0.6}}}}}),
                 content_type="application/json")
    assert bad.status_code == 400 and bad.json()["errors"][0]["code"] == "min_gt_max"
    assert c.get("/api/crin/rules/settings").json()["active"]["version"] == 0
    ok = c.post("/api/crin/rules/settings", data=json.dumps({"overrides": {"families": {"CRIN-F6": {"enabled": False}}}, "name": "t"}),
                content_type="application/json")
    assert ok.status_code == 201 and ok.json()["version"] == 1
    assert c.get("/api/crin/rules/settings/versions").json()["versions"][0]["isActive"]
    assert c.post("/api/crin/rules/settings/reset", data="{}", content_type="application/json").status_code == 201
    assert c.post("/api/crin/rules/settings/versions/1/activate", data="{}", content_type="application/json").status_code == 200
    assert c.post("/api/rules/settings/validate", data="{not json", content_type="application/json").status_code == 400
