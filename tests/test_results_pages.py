"""The CRI and CRIN results pages share one shell (templates/partials/results_shell.html)."""
import pytest
from django.test import Client

PAGES = {
    "cri": ("/analyzer/results/", ["Probable Component / Source(s)", "Probable Indirect Source", "Re-Predict All Spectra",
                                   "Export JSON", "All Extracted Spectra"]),
    "crin": ("/crin/results/", ["Predicted Material Grade \u2022 Component", "Probable Direct Injector Source",
                                "Probable Indirect NaP Source", "History Records", "Export Summary",
                                "All Extracted CRIN Spectra"]),
}
COMMON = ["Spectrum details", "All spectra", "Historic analyst reports", "Add predictions to report",
          'id="wb-list"', 'id="wb-detail"', 'id="wb-search"', 'id="all-spectra-summary-tbody"', 'id="particle-panel"',
          "js/results_workbench.js", "css/results.css", "Detailed Per-Spectrum Predictions"]


@pytest.mark.parametrize("ws", sorted(PAGES))
def test_results_page_uses_the_shared_shell(ws):
    url, own = PAGES[ws]
    html = Client().get(url).content.decode("utf-8")
    for text in COMMON + own:
        assert text in html, f"{ws}: missing {text!r}"


def test_workspace_flag_only_where_it_belongs():
    cri = Client().get(PAGES["cri"][0]).content.decode("utf-8")
    crin = Client().get(PAGES["crin"][0]).content.decode("utf-8")
    assert "CRIN_MODE = true" in crin and "CRIN_MODE = true" not in cri
    assert 'data-workspace="cri"' in cri and 'data-workspace="crin"' in crin


def test_stylesheet_is_served_with_the_workbench_rules():
    from django.contrib.staticfiles import finders
    path = finders.find("css/results.css")
    assert path
    css = open(path, encoding="utf-8").read()
    for cls in (".wb-layout", ".wb-tile", ".wb-el", ".btn-red", ".summary-table", ".el-editor-panel"):
        assert cls in css


HISTORY = {
    "cri": ("/history/", ["Saved Analysis History & Spectrum Predictions", "spectral_lab.db", "New Analysis", "Report / File Name",
                          "System Traceability Audit Log", "Analyst Confirmations & Corrections"]),
    "crin": ("/crin/history/", ["Saved Analysis History & CRIN Spectrum Predictions", "crin_lab.db", "New CRIN Analysis",
                                "Case Reference / File", "Match %", "CRIN System Traceability Audit Log", "CRIN_MODE = true"]),
}


@pytest.mark.parametrize("ws", sorted(HISTORY))
def test_history_page_uses_the_shared_pieces(ws):
    url, own = HISTORY[ws]
    html = Client().get(url).content.decode("utf-8")
    for text in own + ["Saved Analysis Results", "Analyst Feedback", "Audit Trail", 'id="saved-runs-list-panel"',
                       'id="history-search-input"', "Re-Predict All Spectra", 'id="wb-list"', 'id="wb-detail"',
                       "Spectrum details", "All spectra", "Historic analyst reports",
                       "js/results_workbench.js", "js/history_page.js", "css/results.css"]:
        assert text in html, f"{ws}: missing {text!r}"


def test_history_workspaces_do_not_leak_into_each_other():
    cri = Client().get(HISTORY["cri"][0]).content.decode("utf-8")
    assert "CRIN_MODE = true" not in cri and "crin_lab.db" not in cri


@pytest.mark.parametrize("url", ["/", "/crin/", "/analyzer/results/", "/crin/history/"])
def test_header_keeps_only_the_dark_mode_toggle(url):
    html = Client().get(url).content.decode("utf-8")
    assert 'id="global-theme-toggle-btn"' in html
    for gone in ('title="Search Knowledge Base"', 'title="Notifications"', 'title="System Settings"', ">person</span>",
                 "triggerGlobalSearch"):
        assert gone not in html, gone
