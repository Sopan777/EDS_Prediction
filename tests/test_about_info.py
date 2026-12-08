"""The owner of the software is shown in the footer of every page and in Settings > About (CRI and CRIN)."""
import pytest


@pytest.mark.django_db(databases="__all__")
@pytest.mark.parametrize("url", ["/settings/", "/crin/settings/"])
def test_settings_about_names_qmm8_and_the_owner(client, url):
    r = client.get(url)
    assert r.status_code == 200
    html = r.content.decode()
    assert 'id="settings-about"' in html
    assert "QMM8" in html and "Jaywant Nagrale" in html


@pytest.mark.django_db(databases="__all__")
@pytest.mark.parametrize("url", ["/analyzer/report-editor/", "/crin/report-editor/"])
def test_report_editor_offers_the_reviewers(client, url):
    html = client.get(url).content.decode()
    for name in ("Jaywant Nagrale", "Amit Darade"):
        assert f'data-reviewer="{name}"' in html


@pytest.mark.django_db(databases="__all__")
@pytest.mark.parametrize("url", ["/analyzer/", "/crin/analyze/", "/analyzer/report-editor/"])
def test_footer_names_qmm8_and_the_owner(client, url):
    html = client.get(url).content.decode()
    assert 'id="footer-owner"' in html
    assert "QMM8 &bull; Owner: Jaywant Nagrale" in html
