"""
tests/tools/capture_baseline.py
===============================
Capture the behaviour of the UNFIXED code into tests/data/baseline_snapshots/
(task 2, Property 2 "Preservation"). Run once before any engine change:

    python tests/tools/capture_baseline.py            # everything except the test list
    python tests/tools/capture_baseline.py --passing  # also record passing pytest node ids

Production databases are never written: the API calls run against temporary
copies in .pytest_dbs/capture/ (the CRI DB path in database.py is pointed
there too), and the table snapshot only reads the production files.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from tests.tools.baseline_common import (  # noqa: E402
    CRIN_ARTIFACTS, FIXED_INPUTS, KNOWLEDGE_FILES, SNAP, UNMANAGED_TABLES,
    cri_prediction_summary, crin_particle_summary, jsonable_type_map, seeded_compositions, sha256,
)

TMP = ROOT / ".pytest_dbs" / "capture"


def write(name: str, data) -> None:
    SNAP.mkdir(parents=True, exist_ok=True)
    (SNAP / name).write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    print("wrote", name)


def setup_temp_django():
    TMP.mkdir(parents=True, exist_ok=True)
    cri_db, crin_db = TMP / "spectral_lab.db", TMP / "crin_lab.db"
    for p in (cri_db, crin_db):
        if p.exists():
            p.unlink()
    shutil.copy2(ROOT / "spectral_lab.db", cri_db)
    from django.conf import settings
    settings.DATABASES["default"]["NAME"] = cri_db
    settings.DATABASES["crin"]["NAME"] = crin_db
    import database
    database.DB_PATH = cri_db
    import django
    django.setup()
    from django.core.management import call_command
    call_command("migrate", database="default", verbosity=0)
    call_command("migrate", database="crin", verbosity=0)
    database.init_db()


# ---------------------------------------------------------------------------
def capture_hashes():
    write("hashes.json", {
        "crin_artifacts": {p: sha256(ROOT / p) for p in CRIN_ARTIFACTS},
        "knowledge_files": {p: sha256(ROOT / p) for p in KNOWLEDGE_FILES},
    })


def capture_tables():
    out = {}
    for db_name, tables in (("spectral_lab.db", UNMANAGED_TABLES), ("crin_lab.db", ["crin_analysis_history", "crin_audit_logs"])):
        path = ROOT / db_name
        info = {"size_bytes": path.stat().st_size, "tables": {}}
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            present = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in tables:
                if t not in present:
                    info["tables"][t] = {"present": False}
                    continue
                cols = [r[1] for r in con.execute(f"PRAGMA table_info({t})")]
                n = con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                info["tables"][t] = {"present": True, "columns": cols, "rows": n}
        finally:
            con.close()
        out[db_name] = info
    write("tables.json", out)


def capture_crin_particles():
    from crin_engine.particle import predict_crin_particle

    sites = {r["site_key"]: r for r in csv.DictReader(open(ROOT / "data/historic/crin_sites.csv", encoding="utf-8"))}
    spectra = defaultdict(list)
    for line in open(ROOT / "data/historic/crin_spectra.jsonl", encoding="utf-8"):
        r = json.loads(line)
        spectra[r["site_key"]].append(r["values"])
    out = {}
    for key, sp in spectra.items():
        out[key] = crin_particle_summary(predict_crin_particle(sp, location_hint=sites.get(key, {}).get("location")))
    seeded = {}
    for i, comp in enumerate(seeded_compositions()):
        seeded[str(i)] = crin_particle_summary(predict_crin_particle([comp]))
    write("crin_particle_predictions.json", {"historic": out, "seeded": seeded})


def capture_crin_cv():
    sys.path.insert(0, str(ROOT / "training"))
    from training.build_crin_historic_model import cross_validate
    from training.evaluate_crin_historic import load

    sites, spectra = load()
    cv = cross_validate(sites, spectra, 5)
    write("crin_cv.json", {k: cv[k] for k in ("family_acc", "comp_hit@1", "comp_hit@3", "comp_first@1",
                                               "particles_family_labelled", "particles_component_labelled")})


def capture_cri_predictions():
    from services.prediction.engine import run_prediction

    # The CRI snapshots record the rule engine (the shipped CRI default is the historic model since
    # the raw-report data refresh); the preservation tests pin the same engine.
    PINNED = {"engine": "rule_engine"}

    fixed = {}
    for name, inp in FIXED_INPUTS.items():
        res = run_prediction(spectra=inp["spectra"], location=inp.get("location"), ruleset=PINNED)
        fixed[name] = cri_prediction_summary(res)
    historic = {}
    path = ROOT / "data/historic/cri_spectra.jsonl"
    groups = defaultdict(list)
    locs = {}
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        groups[r["site_key"]].append(r["values"])
        locs[r["site_key"]] = r.get("location")
    t0 = time.time()
    for key, sp in groups.items():
        res = run_prediction(spectra=sp, ruleset=PINNED)
        historic[key] = cri_prediction_summary(res)
    print(f"CRI historic particles: {len(historic)} in {time.time() - t0:.0f}s")
    seeded = {}
    for i, comp in enumerate(seeded_compositions()):
        seeded[str(i)] = cri_prediction_summary(run_prediction(spectra=[comp], ruleset=PINNED))
    write("cri_predictions.json", {"fixed": fixed, "historic": historic, "seeded": seeded})


def capture_api_contract():
    from django.test import Client

    c = Client()
    out = {"/api/analyze": {}, "/api/predict-spectrum": {}, "/api/crin/analyze": {}, "/api/crin/predict-spectrum": {}}
    for name, inp in FIXED_INPUTS.items():
        body = {"spectra": inp["spectra"]}
        if inp.get("location"):
            body["location"] = inp["location"]
        r = c.post("/api/analyze", data=json.dumps(body), content_type="application/json")
        out["/api/analyze"][name] = {"status": r.status_code, "types": jsonable_type_map(r.json())}
        r = c.post("/api/predict-spectrum", data=json.dumps({"spectrum": inp["spectra"][0], "spectrum_index": 1}),
                   content_type="application/json")
        out["/api/predict-spectrum"][name] = {"status": r.status_code, "types": jsonable_type_map(r.json())}
        crin_body = {"spectra": inp["spectra"], "particle_location": inp.get("location")}
        r = c.post("/api/crin/analyze", data=json.dumps(crin_body), content_type="application/json")
        out["/api/crin/analyze"][name] = {"status": r.status_code, "types": jsonable_type_map(r.json())}
        r = c.post("/api/crin/predict-spectrum", data=json.dumps({"spectrum": inp["spectra"][0], "spectrumIndex": 1,
                                                                   "location": inp.get("location")}),
                   content_type="application/json")
        out["/api/crin/predict-spectrum"][name] = {"status": r.status_code, "types": jsonable_type_map(r.json())}
    write("api_contract.json", out)


def capture_extraction():
    from services.eds.extractor import extract_all_spectra_from_file

    out = {}
    for p in sorted((ROOT / "data" / "reports").iterdir()):
        if p.suffix.lower() not in (".pdf", ".docx", ".doc"):
            continue
        try:
            spectra, elements, meta = extract_all_spectra_from_file(p)
            out[p.name] = {"spectra": spectra, "analysed_elements": elements,
                           "spectra_count": len(spectra), "metadata_keys": sorted(meta.keys())}
        except Exception as e:
            out[p.name] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    write("extraction.json", out)


def capture_passing_tests():
    junit = TMP / "junit.xml"
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", f"--junitxml={junit}",
           "--ignore=tests/test_bug_exploration.py", "--ignore=tests/test_preservation.py",
           "--ignore=tests/test_production_db_guard.py"]
    subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
    import xml.etree.ElementTree as ET

    tree = ET.parse(junit)
    passed, failed, skipped = [], [], 0
    for tc in tree.iter("testcase"):
        cls = tc.get("classname", "")
        parts = cls.split(".")
        # classname "tests.test_x" or "tests.test_x.TestClass"
        mod_parts = [p for p in parts if p.startswith("test_")][:1]
        if not mod_parts:
            continue
        mod_idx = parts.index(mod_parts[0])
        path = "/".join(parts[: mod_idx + 1]) + ".py"
        node = "::".join([path] + parts[mod_idx + 1:] + [tc.get("name")])
        if tc.find("skipped") is not None:
            skipped += 1
        elif tc.find("failure") is not None or tc.find("error") is not None:
            failed.append(node)
        else:
            passed.append(node)
    write("passing_tests.json", {"passed": sorted(passed), "failed": sorted(failed), "skipped": skipped})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--passing", action="store_true", help="also run pytest and record passing node ids")
    ap.add_argument("--only", nargs="*", default=None)
    a = ap.parse_args()
    steps = {
        "hashes": capture_hashes, "tables": capture_tables, "crin_particles": capture_crin_particles,
        "crin_cv": capture_crin_cv, "extraction": capture_extraction,
        "cri": capture_cri_predictions, "api": capture_api_contract,
    }
    wanted = a.only or list(steps)
    if any(s in wanted for s in ("cri", "api")):
        setup_temp_django()
    for name in wanted:
        steps[name]()
    if a.passing:
        capture_passing_tests()


if __name__ == "__main__":
    main()
