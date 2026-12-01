"""
services/health.py
==================
Readiness checks for monitoring (``/api/health``, ``/api/crin/health``).

The result says whether each dependency works. It contains no report data, no
file paths, no settings values and no error text (details go to the server log).
"""
from __future__ import annotations

import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Dict

from django.conf import settings
from django.db import connections

LOG = logging.getLogger("edax.health")
ROOT = Path(__file__).resolve().parents[1]
MODEL_FILES = {
    "cri_model": ROOT / "rule_engine" / "knowledge" / "cri_historic_model.json",
    "cri_knowledge": ROOT / "rule_engine" / "knowledge" / "materials.json",
    "crin_model": ROOT / "crin_engine" / "knowledge" / "crin_historic_model.json",
    "crin_knowledge": ROOT / "crin_engine" / "knowledge" / "material_families.json",
}


def _database(alias: str) -> bool:
    try:
        with connections[alias].cursor() as cur:
            cur.execute("SELECT 1")
            return cur.fetchone()[0] == 1
    except Exception as err:  # noqa: BLE001 - reported as a failed check
        LOG.warning("health: database %s unavailable: %s", alias, err.__class__.__name__)
        return False


def _writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path, prefix=".health-", delete=True):
            pass
        return True
    except OSError as err:
        LOG.warning("health: storage not writable: %s", err.__class__.__name__)
        return False


def readiness(workspace: str = "all") -> Dict:
    t0 = time.perf_counter()
    checks = {}
    if workspace in ("all", "cri"):
        checks["database_cri"] = _database("default")
        checks["cri_model"] = MODEL_FILES["cri_model"].is_file()
        checks["cri_knowledge"] = MODEL_FILES["cri_knowledge"].is_file()
    if workspace in ("all", "crin"):
        checks["database_crin"] = _database("crin")
        checks["crin_model"] = MODEL_FILES["crin_model"].is_file()
        checks["crin_knowledge"] = MODEL_FILES["crin_knowledge"].is_file()
    data_dir = getattr(settings, "EDAX_DATA_DIR", None)
    if data_dir:
        checks["storage_writable"] = _writable(Path(data_dir))
        checks["output_storage_writable"] = _writable(Path(settings.EDAX_OUTPUT_DIR))
    ok = all(checks.values())
    return {"status": "ok" if ok else "degraded", "checks": checks,
            "check_ms": round((time.perf_counter() - t0) * 1000, 1)}
