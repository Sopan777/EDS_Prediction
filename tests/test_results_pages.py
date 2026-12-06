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
