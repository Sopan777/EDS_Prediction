"""
python manage.py backup_data --dest <directory>

Consistent backup of everything the application writes:

- both SQLite databases (``default`` = CRI, ``crin`` = CRIN), copied with SQLite's online
  backup API, so a backup can be taken while the service runs;
- the generated batch workbooks (``EDAX_OUTPUT_DIR``) and uploaded media (``MEDIA_ROOT``).

The backup is a new directory ``<dest>/edax-backup-<UTC timestamp>/`` with a
``manifest.json`` (SHA-256 of every file, applied migrations, row counts of the rule
tables). Restore with ``python manage.py restore_data``.
"""
import hashlib
import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

DB_FILES = {"default": "cri.sqlite3", "crin": "crin.sqlite3"}


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sqlite_copy(src: Path, dst: Path) -> None:
    """Online, transactionally consistent copy (sqlite3 backup API)."""
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(dst)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()


def integrity_ok(path: Path) -> bool:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        con.close()


def db_summary(path: Path) -> dict:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        out = {"migrations": sorted(f"{a}.{n}" for a, n in con.execute("SELECT app, name FROM django_migrations"))
               if "django_migrations" in tables else []}
        out["rows"] = {t: con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in sorted(tables)
                       if not t.startswith("sqlite_")}
        return out
    finally:
        con.close()


class Command(BaseCommand):
    help = "Back up both databases, generated workbooks and uploads into a new directory"

    def add_arguments(self, parser):
        parser.add_argument("--dest", required=True, help="directory that receives the backup folder")

    def handle(self, *args, **opts):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        target = Path(opts["dest"]).resolve() / f"edax-backup-{stamp}"
        if target.exists():
            raise CommandError(f"{target} already exists")
        (target / "databases").mkdir(parents=True)
        manifest = {"created_utc": stamp, "format": 1, "databases": {}, "files": {}}
        for alias, name in DB_FILES.items():
            src = Path(settings.DATABASES[alias]["NAME"])
            if not src.is_file():
                raise CommandError(f"database '{alias}' not found; run the migrations first")
            dst = target / "databases" / name
            sqlite_copy(src, dst)
            if not integrity_ok(dst):
                raise CommandError(f"backup of '{alias}' failed the SQLite integrity check")
            manifest["databases"][alias] = {"file": f"databases/{name}", "sha256": sha256(dst)} | db_summary(dst)
        for label, root in (("outputs", Path(settings.EDAX_OUTPUT_DIR)), ("media", Path(settings.MEDIA_ROOT))):
            if not root.is_dir():
                continue
            for f in sorted(p for p in root.rglob("*") if p.is_file() and not p.name.startswith(".")):
                rel = Path(label) / f.relative_to(root)
                (target / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, target / rel)
                manifest["files"][rel.as_posix()] = sha256(target / rel)
        (target / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True), encoding="utf-8")
        self.stdout.write(self.style.SUCCESS(str(target)))
        return None
