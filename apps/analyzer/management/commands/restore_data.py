"""
python manage.py restore_data --from <backup directory> --yes

Restores a backup written by ``backup_data``. Stop the web service first.

1. Every file is checked against ``manifest.json`` (SHA-256) and both databases must pass
   SQLite's integrity check; nothing is changed when a check fails.
2. The current databases are copied next to themselves as
   ``<name>.pre-restore-<UTC timestamp>`` before they are replaced.
3. The databases are restored with SQLite's backup API, then checked again; the
   generated workbooks and uploaded media are copied back.

Run ``python manage.py migrate`` and ``migrate --database=crin`` afterwards when the
application is newer than the backup.
"""
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections

from .backup_data import DB_FILES, integrity_ok, sha256, sqlite_copy


class Command(BaseCommand):
    help = "Restore databases, generated workbooks and uploads from a backup_data directory"

    def add_arguments(self, parser):
        parser.add_argument("--from", dest="source", required=True)
        parser.add_argument("--yes", action="store_true", help="confirm that the current data is replaced")

    def handle(self, *args, **opts):
        src = Path(opts["source"]).resolve()
        mf = src / "manifest.json"
        if not mf.is_file():
            raise CommandError(f"{src} has no manifest.json")
        manifest = json.loads(mf.read_text(encoding="utf-8"))
        # 1. verify before touching anything
        for alias, info in manifest["databases"].items():
            f = src / info["file"]
            if not f.is_file() or sha256(f) != info["sha256"]:
                raise CommandError(f"database file for '{alias}' is missing or does not match the manifest")
            if not integrity_ok(f):
                raise CommandError(f"database file for '{alias}' failed the SQLite integrity check")
        roots = {"outputs": Path(settings.EDAX_OUTPUT_DIR).resolve(), "media": Path(settings.MEDIA_ROOT).resolve()}
        for rel, digest in manifest["files"].items():
            label, _, rest = rel.partition("/")
            if label not in roots or not (roots[label] / rest).resolve().is_relative_to(roots[label]):
                raise CommandError(f"{rel} is outside the output and media folders")
            if not (src / rel).is_file() or sha256(src / rel) != digest:
                raise CommandError(f"{rel} is missing or does not match the manifest")
        if not opts["yes"]:
            raise CommandError("verification passed; add --yes to replace the current data")
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        for alias in DB_FILES:
            if alias not in manifest["databases"]:
                continue
            connections[alias].close()
            target = Path(settings.DATABASES[alias]["NAME"])
            target.parent.mkdir(parents=True, exist_ok=True)
            # 2. safety copy of the current database
            if target.is_file():
                sqlite_copy(target, target.with_name(f"{target.name}.pre-restore-{stamp}"))
            # 3. restore and re-check
            sqlite_copy(src / manifest["databases"][alias]["file"], target)
            if not integrity_ok(target):
                raise CommandError(f"restored '{alias}' failed the integrity check; the pre-restore copy is kept")
        for rel in manifest["files"]:
            label, _, rest = rel.partition("/")
            dst = roots[label] / rest
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src / rel, dst)
        self.stdout.write(self.style.SUCCESS(f"restored {len(manifest['databases'])} databases and "
                                             f"{len(manifest['files'])} files from {src}"))
        return None
