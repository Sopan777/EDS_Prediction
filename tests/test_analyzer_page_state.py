"""The CRI Analyze page hands its server state to the page script as JSON (Python True/False/None broke it)."""
import json
import re

import pytest


@pytest.mark.django_db(databases="__all__")
def test_cri_analyzer_inline_state_is_valid_json(client):
    html = client.get("/analyzer/").content.decode()
    for name in ("PRESETS_DATA", "ACTIVE_FAMILY", "DATASET_ELEMENTS"):
        m = re.search(rf"window\.{name} = (.*);\n", html)
        assert m, name
        json.loads(m.group(1))
