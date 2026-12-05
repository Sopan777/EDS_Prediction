"""
services/eds/report_store.py
============================
Keeps the uploaded Word report of an analysis, so the report editor can write the reviewed
predictions back into it. Files live in ``MEDIA_ROOT/report_sources/`` (not served to the
browser; under the Bosch profile MEDIA_ROOT is on persistent storage). Legacy ``.doc`` uploads
are stored as they were uploaded; the writer turns them into ``.docx``.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional, Tuple

from django.conf import settings

WORD_SUFFIXES = (".docx", ".doc")
_ID = re.compile(r"^[A-Za-z0-9_-]{4,64}$")
MAX_AGE_DAYS = 30


def _root() -> Path:
    return Path(settings.MEDIA_ROOT) / "report_sources"


def _paths(analysis_id: str) -> Tuple[Path, Path]:
    if not _ID.match(analysis_id or ""):
        raise ValueError("invalid analysis id")
    return _root() / f"{analysis_id}.bin", _root() / f"{analysis_id}.json"


def is_word(filename: Optional[str]) -> bool:
    return bool(filename) and filename.lower().endswith(WORD_SUFFIXES)


def save(analysis_id: str, workspace: str, filename: str, data: bytes) -> None:
    blob, meta = _paths(analysis_id)
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(data)
    meta.write_text(json.dumps({"filename": Path(filename).name, "workspace": workspace,
                                "saved": time.time()}), encoding="utf-8")
    purge_old()


def load(analysis_id: str, workspace: str) -> Optional[Tuple[str, bytes]]:
    """(original file name, bytes) or None when nothing is stored for this analysis."""
    blob, meta = _paths(analysis_id)
    if not blob.is_file() or not meta.is_file():
        return None
    info = json.loads(meta.read_text(encoding="utf-8"))
    if info.get("workspace") != workspace:
        return None
    return info["filename"], blob.read_bytes()


def purge_old(max_age_days: int = MAX_AGE_DAYS) -> None:
    """Delete stored reports older than ``max_age_days`` (uploaded customer data is not kept forever)."""
    root = _root()
    if not root.is_dir():
        return
    limit = time.time() - max_age_days * 86400
    for p in root.iterdir():
        try:
            if p.is_file() and p.stat().st_mtime < limit:
                p.unlink()
        except OSError:
            pass
