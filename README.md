# DHATU BODH EDAX (धातु बोध)

EDS (energy-dispersive X-ray spectroscopy) particle analysis for common-rail injector
failure investigations. An analyst uploads an EDS report or types in compositions; the
application identifies the material family of each particle, ranks the injector
components it most probably came from, and suggests indirect (process / cleaning-area)
sources. Every result keeps an "unknown" or "ambiguous" answer when the evidence is weak,
and no confidence is ever reported as 100 %.

The application has two workspaces with separate databases:

| Workspace | Purpose | Database |
|---|---|---|
| **CRI** - Customer Rejection Investigation | Material family, grade and component of particles found in rejected injectors | `spectral_lab.db` |
| **CRIN** - Customer Rejection Investigation and Notification (NaP) | Direct injector source and indirect NaP-station source of particles | `crin_lab.db` |

Only EDS reports are used, for prediction and for the historic training data.

## Prediction accuracy

Measured on the historic analyst reports with complaint-grouped 5-fold cross-validation:
all particles of one complaint are either in the training part or in the test part, never
both. *Family* = material family equals the analyst's chemistry; *hit@3* = one of the top
three predicted components is in the analyst's "probable injector source" list.

| Workspace (default engine) | Particles (family / component labels) | Family accuracy | Component hit@1 | Component hit@3 | First-listed source @1 |
|---|---|---|---|---|---|
| CRI - historic particle model, rule-engine fallback | 713 / 281 | **87.9 %** | **76.5 %** | **87.5 %** | 63.4 % |
| CRI - rule engine only (previous default) | 713 / 281 | 62.0 % | 30.3 % | 43.4 % | 25.6 % |
| CRIN - historic particle model, rule-engine fallback | 423 / 299 | **89.6 %** | **90.6 %** | **94.0 %** | 86.6 % |
| CRIN - rule engine only | 423 / 299 | 81.6 % | 81.9 % | 94.0 % | 52.2 % |

CRI by component (hit@1 / hit@3): Injector Body (118 particles) 65 % / 89 %,
Magnet Core (57) 88 % / 93 %, IC Stud (23) 17 % / 100 %, Nozzle Needle (14) 50 % / 100 %,
Nozzle Body (13) 92 % / 92 %, Sealing Ring (13) 92 % / 100 %, Magnet Nut (11) 91 % / 91 %.
Armature Plate, Armature Guide and VFK Shim have no labelled particles and are reported as
"insufficient data". CRI validation is marked *partial*: 7 of 257 complaints have no raw
report and use only the tabular export rows.

Details and per-family figures: [docs/cri_engine_comparison.md](docs/cri_engine_comparison.md)
(CRI) and [docs/crin-historic-model.md](docs/crin-historic-model.md) (CRIN). The batch
workbook `outputs/historic_batch_latest.xlsx` lists every historic particle with its
prediction (`python manage.py run_historic_batch`).

## Project layout

```
config/            Django settings, URLs, WSGI/ASGI, database router (CRIN -> crin_lab.db)
apps/              Django applications (views, URLs, models, migrations)
  analyzer/        CRI dashboard, upload/extract/analyze API, management commands
  crin/            CRIN workspace: pages, API, models and migrations (crin_lab.db)
  history/  knowledge/  reports/  users/  feedback/   CRI pages and APIs
  rules/           Versioned prediction rule sets and the rule settings pages
services/          Shared application services
  eds/             Report ingestion: PDF/Word/Excel/CSV extraction, analyst-report parsers,
                   particle grouping of uploaded reports
  prediction/      CRI prediction orchestration and history persistence
  crin/            CRIN prediction orchestration
  rules/           Active rule set resolution for both workspaces
  knowledge/  audit/  common/
rule_engine/       CRI engines: family scoring, component fingerprints, historic particle
                   model; knowledge/ holds materials.json, fingerprints, the trained model
crin_engine/       CRIN engines: family scoring and historic particle model; knowledge/
isp/               Internal-source (component) prediction used by /api/v2/predict
indirect_engine/   Indirect (cleaning-area) source prediction; knowledge/ reference JSON
database.py        Raw SQLite helpers for the CRI tables created by init_db (unmanaged)
templates/ static/ User interface (Django templates, JavaScript, CSS)
data/              Reference inputs: Cleaning area.xlsx, historic datasets (data/historic/),
                   sample reports used by the tests (data/reports/)
data_prep/         Phase-1 data preparation; out/ holds its generated tables (read by isp)
training/          Offline scripts that build datasets, train models and validate rules
validation/        Leave-one-out validation scripts and results (read by /api/validate)
tests/             pytest suite, release checks and JavaScript tests
docs/              Setup, architecture and technical references
```

See [docs/architecture.md](docs/architecture.md) for how a request flows through these
packages.

## Setup

Requirements: Python 3.10–3.12 (64-bit). Legacy Word 97–2003 `.doc` reports are read directly in Python. Encrypted reports and older Word formats should be saved as unencrypted `.docx` files before upload.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1          # Linux / macOS: source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate                    # CRI database (spectral_lab.db)
python manage.py migrate --database=crin    # CRIN database (crin_lab.db)
python manage.py runserver 127.0.0.1:8000
```

Open http://127.0.0.1:8000/ for CRI and http://127.0.0.1:8000/crin/ for CRIN. The CRI
history tables are created on first start by `database.init_db()`; `python manage.py
init_db` creates them explicitly. The settings read `DJANGO_SECRET_KEY` and `DJANGO_DEBUG`
from the environment (see `.env.example`); set both, and restrict `ALLOWED_HOSTS` in
`config/settings.py`, before running outside a development machine. More detail:
[docs/setup.md](docs/setup.md).

## Main pages

| CRI | CRIN | |
|---|---|---|
| `/` | `/crin/` | Dashboard |
| `/analyzer/` | `/crin/analyze/` | Upload a report or enter compositions, then predict |
| `/history/` | `/crin/history/` | Past analyses |
| `/knowledge/` | `/crin/knowledge/` | Material families, components, ratio gates |
| `/knowledge/?tab=rules` | `/crin/knowledge/?tab=rules` | Prediction rule sets in the Knowledge Base (versioned; changes apply in memory, the knowledge files are not edited). `/settings/rules/` redirects here |
| `/reports/` | `/crin/reports/` | Reports |

The REST API is described in [docs/api.md](docs/api.md).

## Tests

```powershell
python -m pytest -q                          # full suite, including the slow release checks
python -m pytest -q -m "not slow"            # quick run (about 2 minutes faster)
node --test tests/js                         # results-page JavaScript
```

Tests use their own databases under `.pytest_dbs/`; `tests/test_production_db_guard.py`
fails if a test touches `spectral_lab.db` or `crin_lab.db`. `tests/test_preservation.py`
holds the release checks: the CRIN cross-validation floor, the API field contract, no
certainty values, only EDS reports in the datasets, and pinned prediction snapshots. Tests
that need customer report folders skip when those folders are absent.

Result on this revision: 381 passed, 159 skipped (legacy rule-engine suite and tests that
need local report folders); JavaScript 8 passed.

## Rebuilding the historic models

The raw analyst reports are customer data and are not in the repository. With the report
folders in `data/crin_reports_raw/` and `data/cri_reports_raw/` (existing `*_reports_docx/` inputs remain supported):

```powershell
python training/build_crin_historic_dataset.py; python training/build_crin_historic_model.py
python training/build_cri_historic_dataset.py;  python training/build_cri_historic_model.py
python training/evaluate_cri_historic.py --compare
python training/validate_rules.py --workspace both --write-proposal
```

## Branches

| Branch | Contents |
|---|---|
| `main` | The application |
| `deploy/render` | Docker image and settings for Render |
| `security/bosch-sso` | Company single sign-on and workspace access control |
| `archive/development` | Development notes, agent plans, debugging scripts and exploratory tests removed from `main` (index: `development_archive/ARCHIVE_INDEX.md`) |
