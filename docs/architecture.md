# DHATU BODH EDAX - Architecture

## Request flow

```
Browser (templates/ + static/js)
   |  upload report / JSON spectra
   v
apps/analyzer (CRI)              apps/crin (CRIN)
/api/extract, /api/analyze       /api/crin/extract, /api/crin/analyze
   |                                  |
   +--> services/eds  ----------------+   extract spectra, group them by analyst particle
   |                                  |
   v                                  v
services/prediction/engine.py    services/crin/engine.py
 run_prediction()                 run_crin_prediction()
   |  rule set: services/rules       |  rule set: services/rules
   v                                  v
rule_engine/ (CRI)               crin_engine/ (CRIN)
 scoring.py  family score         scoring.py  per-spectrum family score
 component_scoring.py             particle.py historic particle model
 historic_particle.py historic particle model
   |                                  |
   +--> indirect_engine/  (cleaning-area indirect source, both workspaces)
   +--> isp/              (internal-source prediction, CRI)
   v                                  v
spectral_lab.db                  crin_lab.db          (config/db_router.py routes the crin app)
```

## Packages

| Package | Owns | Used by |
|---|---|---|
| `config/` | Settings, root URLs, WSGI/ASGI, `CRINDatabaseRouter` | Django |
| `apps/analyzer/` | CRI pages, extract/analyze/predict APIs, `init_db` and `run_historic_batch` commands | browser, API |
| `apps/crin/` | CRIN pages and API, CRIN history and audit models (migrations `0001`-`0002`) | browser, API |
| `apps/rules/` | Versioned rule sets (`CRIRuleSet`, migration `0001`), schema validator, settings pages | browser, API |
| `apps/history`, `knowledge`, `reports`, `users`, `feedback` | CRI pages and APIs over the tables created by `database.init_db()` | browser, API |
| `services/eds/` | Report ingestion: `extractor.py` (entry point), PDF table extraction (`eds_extractor`, `eds_geometry`, `eds_pipeline`), direct Word 97–2003 ingestion (`doc_binary`), analyst-report parsers, `report_sites.py` particle grouping | views, `training/` |
| `services/prediction/` | CRI orchestration: rule engine, historic model, per-particle results, history row | `apps/analyzer` |
| `services/crin/` | CRIN orchestration: per-spectrum rule engine, per-particle historic model | `apps/crin` |
| `services/rules/` | Resolves the active rule set and turns it into engine parameters | both engines |
| `rule_engine/` | CRI family scoring, component fingerprints, CRI historic particle model, label vocabulary; `knowledge/` data files | `services/prediction` |
| `crin_engine/` | CRIN family scoring, historic particle model, label vocabulary; `knowledge/` data files | `services/crin` |
| `indirect_engine/` | Indirect source prediction from `data/Cleaning area.xlsx` (cached as `knowledge/cleaning_area_reference.json`) | both workspaces |
| `isp/` | Internal-source prediction; reads `data_prep/out/` | `/api/v2/predict`, CRI analysis |
| `database.py` | Raw SQLite access to the unmanaged CRI tables; follows `settings.DATABASES['default']` | CRI apps |
| `training/` | Offline: dataset builders, model training, cross-validation, rule validation, batch workbook | developers; `run_historic_batch` command |
| `data_prep/`, `validation/` | Offline data preparation and leave-one-out validation; their result files are read at runtime | developers, `isp`, `/api/validate` |

## Databases

- `spectral_lab.db` (alias `default`): CRI. Its analysis, audit, user, gate and preset tables
  are unmanaged and created by `database.init_db()`; Django manages `cri_rule_sets` and the
  framework tables.
- `crin_lab.db` (alias `crin`): CRIN history, audit log and `crin_rule_sets`
  (`python manage.py migrate --database=crin`).

## Prediction engines

Both workspaces default to the historic particle model with the rule engine as fallback.
The particle model is fitted on analyst-labelled particles from historic EDS reports
(one prototype per particle, kernel density per material class, location prior, historic
component priors re-ranked by composition). When it abstains, the rule-engine result is
the headline; the rule-engine answer is always returned under `ruleEngine`. The engine
and its thresholds can be changed per workspace in the rule settings (`rule_engine`,
`historic_model`, `combined`); rule sets are applied in memory and never edit the
knowledge files.

Uploaded Word reports are grouped by the analyst's particle sites
(`services/eds/report_sites.py`); each particle is predicted separately and the particle
with the most spectra is the headline result.

## Security

- All computation runs locally; no external services are called.
- Only the rule settings API (`apps/rules`) enforces the Django CSRF token. The other JSON
  APIs (analyze, extract, history, knowledge, gates, users, feedback, reports) are
  `csrf_exempt`, and the application has no login on `main`. Run it only on a trusted
  network; the `security/bosch-sso` branch adds single sign-on and access control.
- Ratio-gate, rule-set and knowledge edits write an audit record.
