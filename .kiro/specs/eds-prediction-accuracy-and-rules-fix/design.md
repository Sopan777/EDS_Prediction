# EDS Prediction Accuracy and Rules Fix Bugfix Design

## Overview

DHATU BODH EDAX has two prediction workspaces. CRI uses the rule engine (`rule_engine/scoring.py` for families, `rule_engine/component_scoring.py` and `isp/` for components). CRIN uses a spectrum-level rule engine (`crin_engine/scoring.py`) plus a particle model fitted on historic analyst labels (`crin_engine/particle.py`), combined in `services/crin/engine.py`.

The defects in `bugfix.md` fall into seven areas. Each area gets a targeted fix that leaves the CRIN baseline and the existing API contracts alone:

| Area | Requirements | Fix in one line |
|---|---|---|
| A. CRI historic dataset and evaluation | 1.1, 1.3, 1.4, 2.1, 2.3, 2.4 | Build `data/historic/cri_*` the same way as the CRIN set, with a cleaning step and a "partial" mode, and evaluate with complaint-grouped CV. |
| B. Weak CRI components | 1.2, 2.2 | Add a CRI particle model (`rule_engine/historic_particle.py`) that re-ranks components within the rule-engine family using historic analyst priors by location. |
| C. Rule customization | 1.5–1.7, 2.5–2.7 | Versioned per-workspace rule sets stored in each workspace's database, applied as in-memory overrides. Knowledge files are never written. |
| D. UI | 1.8, 1.9, 2.8, 2.9 | Render the CRIN particle payload, show "not available" for missing fields, fix cross-workspace leaks, and add page-load smoke tests. |
| E. Family → component rule validation | 1.10–1.13, 2.10–2.13 | Per-rule validation report against historic labels, label/chemistry mismatch flags, and reviewed corrections to the shipped defaults. |
| F. Batch test and Excel export | 1.14, 2.14 | `training/run_historic_batch.py` writes one openpyxl workbook for CRI and CRIN, also downloadable from the UI. |
| G. Test infrastructure and review findings | 1.15, 1.16, 2.15, 2.16 | `pytest-django` with migrated test databases for both workspaces, plus a list of defects found in the other modules. |

### Facts found on disk that shape this design

- **Raw CRI reports are mostly missing.** The search of `C:\Users\A\Downloads` (recursive) and `data/` found 9 files named `*CRI.I*`. Of these, 5 are CRI reports in `data/reports/` (26-189 and 26-96 as `.docx`; 26-146, 26-108 and 26-130 as `.pdf`). Two are CRI reports that were filed in the CRIN corpus (`data/crin_reports_raw/CRIN/0 Km/0km-CRI.I.24.16...doc` and `0km_M&M_CRI.I.24.70_113 ...doc`), and the other 2 are their `.fromdoc.docx` conversions. The CRI internal dataset refers to reports such as `CRI/0 Km/0Km CRI.I. 24-51 ... .doc`. None of those `.doc` files are on disk, and `data/primary/`, `data/cri_reports_raw/` and `data/EDS Consolidation.xlsx` do not exist.
- **Tabular CRI labels exist outside the repo.** `C:\Users\A\Downloads\EDS_Internal_Report_Particle_Dataset(2).csv` has 463 site rows. Each row has `source_file`, `report_date`, `location`, `chemistry`, `probable_injector_source` and up to 5 wide spectra (`Spectrum_k_In`, `Spectrum_k_C`, …). 164 rows have an empty source. `(1).csv` holds the same rows without `report_date`. `eds_spectra_clean(1).csv` has 575 long-format spectrum rows.
- **The `In` column is a header artefact.** In shifted rows, the `In` column holds the value that belongs to `C`. For example, `eds_spectra_clean` row 1 reads `In=2.27, C=1.22, O=1.16, Mn=95.36, Fe=100.0`. Shifted left by one column, this gives C 2.27, O 1.22, Mn 1.16, Fe 95.36 and Total 100.0. The column comes from the report's "In stats." header being read as indium.
- **Binary garbage appears in text fields.** It shows up as Word binary fragments, e.g. `rtv„?¤¦¼¾Àæ...material source`, and as `[pic] [pic]`.
- **The 7 test failures all have one cause.** All 7 fail with `OperationalError: no such table: django_session`. The tests use `django.test.Client` against the real `spectral_lab.db`, which has no Django built-in tables. `@pytest.mark.django_db` is present in `tests/test_crin_engine.py` but is an unknown mark, because `pytest-django` is not installed. The current run gives 177 passed, 159 skipped and 7 failed.
- **CRI history tables are unmanaged.** `apps/history`, `apps/knowledge`, `apps/users`, `apps/reports` and `apps/feedback` declare `managed = False`. Their tables are created by `database.init_db()` through a raw `sqlite3` connection to a hard-coded `spectral_lab.db` path. Only `apps/crin` has migrations.

## Glossary

- **Bug_Condition (C)**: The set of inputs and situations in `bugfix.md` 1.1–1.16 where the system currently gives a wrong, missing or unvalidated result (see `isBugCondition`).
- **Property (P)**: The required behaviour for inputs in C (see `expectedBehavior` and Correctness Properties 1, 3–9).
- **Preservation**: Behaviour for inputs outside C that must not change (requirements 3.1–3.9, Property 2 and Properties 10–13).
- **F / F'**: The original code / the fixed code.
- **Workspace**: `cri` (default DB `spectral_lab.db`) or `crin` (DB alias `crin`, `crin_lab.db`). `config/db_router.py` routes by app label.
- **Particle / site**: One "Site of Interest" in a report. The analyst labels a particle, not a spectrum.
- **Complaint id**: A stable key such as `CRI.I.24-51` or `CRIN.I.23-49`, used for grouped splits so that no complaint is in both training and test data.
- **Shipped defaults**: The knowledge files in the repository: `rule_engine/knowledge/materials.json`, `component_fingerprints.json`, `crin_engine/knowledge/material_families.json`, `injector_components.json`, `crin_historic_model.json`, and the module constants in `rule_engine/scoring.py` and `crin_engine/particle.py`.
- **Rule set**: An immutable, versioned record of user overrides for one workspace (`PredictionRuleSet`). The *effective rules* are the shipped defaults with the rule set applied in memory.
- **Engine**: `rule_engine`, `historic_model` or `combined` (defined in C.6).
- **hit@k**: Any of the top-k predicted components appears in the analyst's "Probable injector source" list. **first@1**: The top-1 equals the first listed source.
- **Low-prior tier**: Components kept in a family's list that the historic data does not support. They are shown after all supported components and marked "low prior (no historic support)".
- **Label/chemistry mismatch**: A labelled particle whose analyst component contradicts its measured material class, e.g. Valve Piece (100Cr6, CR_BEARING) measured as TOOL_HSS.
- **`predict_crin_particle`**: The particle-model inference in `crin_engine/particle.py` (line 387).
- **`run_crin_prediction` / `run_prediction`**: Service entry points in `services/crin/engine.py` (line 197) and `services/prediction/engine.py` (line 257).

## Bug Details

### Bug Condition

The bug manifests in seven independent situations. The CRI path has no historic-label validation and no data-cleaning rules. Components that share a steel cannot be separated by composition alone. Rule settings cannot be set, validated, persisted or recorded. The results page ignores the CRIN particle payload and mixes workspaces. Family component lists are unvalidated. There is no batch export. The test databases are not migrated.

**Formal Specification:**
```
FUNCTION isBugCondition(input)
  INPUT: input = (kind, payload, workspace)
         kind IN {CRI_VALIDATION, CRI_PARTICLE, CRI_SOURCE_ROW, RULE_EDIT,
                  RESULT_RENDER, PAGE_LOAD, FAMILY_RULE, LABELLED_ROW,
                  BATCH_RUN, TEST_RUN}
  OUTPUT: boolean

  CASE kind OF
    CRI_VALIDATION:                                         // 1.1, 1.4
      RETURN workspace = 'cri'
             AND NOT exists(groupedValidationReport('cri'))
    CRI_PARTICLE:                                           // 1.2
      RETURN workspace = 'cri'
             AND payload.analystFirstComponent IN
                 {CRI_INJECTOR_BODY, ARMATURE_PLATE, ARMATURE_GUIDE, VFK_SHIM}
             AND payload.analystFirstComponent NOT IN top3(F(payload.spectra, payload.location))
    CRI_SOURCE_ROW:                                         // 1.3
      RETURN hasBinaryGarbage(payload.textFields)
             OR columnShifted(payload)          // In column non-empty, a trailing ~100 'Total'
             OR isZeroSpectrum(payload)
    RULE_EDIT:                                              // 1.5, 1.6, 1.7
      RETURN payload.setting IN {familyEnabled, elementBand, threshold,
                                 familyComponents, locationPriorWeight,
                                 abstention, engine}
    RESULT_RENDER:                                          // 1.8
      RETURN workspace = 'crin'
             AND (hasKey(payload, 'particles') OR hasKey(payload, 'predictionModel')
                  OR hasKey(payload, 'ruleEngine'))
    PAGE_LOAD:                                              // 1.9
      RETURN payload.route IN workspaceRoutes(workspace)
             AND (serverError(payload.route) OR jsError(payload.route)
                  OR linkLeavesWorkspace(payload.route) OR deadControl(payload.route))
    FAMILY_RULE:                                            // 1.10, 1.11, 1.12
      RETURN payload.family IN knowledgeFamilies(workspace)
             AND (NOT exists(ruleValidation(payload.family))
                  OR EXISTS c IN payload.family.components: historicSupport(c, family) = 0
                  OR EXISTS c: historicSupport(c, family) >= MIN_SUPPORT
                               AND c NOT IN payload.family.components)
    LABELLED_ROW:                                           // 1.13
      RETURN expectedClass(payload.analystComponent) != measuredClass(payload.spectra)
             AND measuredClassProbability(payload.spectra) >= MISMATCH_P
    BATCH_RUN:                                              // 1.14
      RETURN TRUE                                           // no batch run or workbook exists
    TEST_RUN:                                               // 1.15
      RETURN payload.checkout = 'fresh'
             AND testUsesDjangoDB(payload.test)
  END CASE
END FUNCTION
```

`isBugCondition` also covers 1.16 (unreviewed modules) through the review findings listed in Fix Implementation G.3. Each finding is a concrete input that currently misbehaves.

### Examples

- **1.1 / 1.4**: `python training/evaluate_crin_historic.py` exists, but nothing equivalent exists for CRI. The only CRI figures are leave-one-spectrum-out numbers in `validation/results/validation_summary.md` (component top-1 62.89%, top-3 95.06% for components with ≥5 spectra). Expected: a grouped-CV report `data/historic/cri_validation.json` marked `"status": "partial"`, which lists the missing raw inputs.
- **1.2**: `validation_summary.md` gives top-1 / top-3 of 25% / 75% for CRI Injector Body, 14% / 86% for Armature Plate, 0% / 50% for Armature Guide and 0% / 75% for VFK Shim. The cause is that F1a lists 15 components and F2 lists 7, and fingerprint distance cannot separate parts made from the same steel. Expected: hit@3 above the grouped-CV baseline for each, or "insufficient data".
- **1.3**: The `eds_spectra_clean` row from `CRI.Z. 25-09` reads `In=2.27, C=1.22, O=1.16, Mn=95.36, Fe=100.0`. If used as is, this is Mn 95% steel, a non-existent material. Expected: repaired to `C=2.27, O=1.22, Mn=1.16, Fe=95.36` and counted as `repaired:column_shift`.
- **1.5 / 1.6**: A user cannot remove MAGNET_HOUSING from CRIN-F4. Editing `material_families.json` by hand to `"Cr": {"min": 2.2, "max": 0.6}` is accepted silently. Expected: rejected with `families.CRIN-F4.element_bands.Cr: min (2.2) must be <= max (0.6)`.
- **1.8**: A CRIN analysis returns `particles[0].candidateComponents[0].notes = "historic analyst reports"`, but `static/js/results.js` never reads `particles`, `predictionModel` or `ruleEngine`. Expected: a particle panel with family, ranked candidates with notes and basis, model and rule-engine outputs, and abstention state.
- **1.9**: `results.js` reads and writes only the `DHATU_LATEST_PREDICTION` key (lines 53 and 80), and `analyzer.js` mirrors every result to that key (line 802). After a CRIN analysis, opening `/analyzer/results/` therefore shows the CRIN result inside the CRI workspace. `repredictAllSpectra` posts to a hard-coded `/api/analyze` (line 910), so "Re-Predict All" on the CRIN results page runs the CRI engine and writes into CRI history. `_reconstruct_full_result_from_crin_history` in `apps/crin/views.py` calls `predict_single_crin_spectrum_full(spec_meta=..., particle_location=..., injector_model=..., case_ref=..., fallback_elements=...)`. None of those keyword arguments exist, so the TypeError is swallowed by `except Exception: pass` and legacy CRIN records disappear from the history page.
- **1.10 / 1.11**: CRIN-F4 lists `MAGNET_CORE, MAGNET_SLEEVE, MAGNET_HOUSING, ARMATURE_PLATE`. In the CRIN CV, INJECTOR_BODY is the first listed source for 204 of 299 component-labelled particles, most of them with Cr-Mn chemistry. INJECTOR_BODY is not in the F4 list, so it is never suggested when the rule engine runs alone. CRI F1a lists 15 components with no ordering by historic support.
- **1.13**: Rows in `CRIN_Spectra_Consolidation.csv` labelled `Valve piece` (54 rows) with W/Mo/V levels typical of HSS. Today they count as Valve Piece evidence. Expected: flagged and excluded from pruning decisions.
- **1.15**: `pytest -q` on a fresh checkout fails `test_crin_database_isolation`, the three tests in `test_django_app.py`, `test_api_predict_endpoints_with_docx`, `test_indirect_predict_api_and_analyze_integration` and `test_django_v2_predict_and_reconciliation_endpoints`, all with `no such table: django_session`.
- **Edge case**: A CRI component with fewer than `MIN_EVAL_SUPPORT = 5` labelled particles in the grouped test folds is reported as `"insufficient data (n=3)"`, with no accuracy figure.

## Expected Behavior

### Preservation Requirements

**Unchanged Behaviors:**
- CRIN particle predictions with default rule settings keep complaint-grouped 5-fold CV at or above family accuracy 0.896, comp hit@1 0.8696, hit@3 0.9231 and first@1 0.8395 (3.1). The fold assignment is unchanged: `md5(report_id) % 5`, from `training/build_crin_historic_model.py`.
- Every field that `results.js`, `analyzer.js` and the history templates read today stays present with the same name and type (3.2). This includes `predictionModel`, which stays a string; new structured data goes into new keys.
- Abstention (`unknown`, `ambiguous`, `insufficient_data`) and ranked candidate lists stay. No confidence, compatibility or probability reaches 1.0 (caps of 0.95 stay in `rule_engine/scoring.py` `MAX_COMPATIBILITY` and in `crin_engine/particle.py`) (3.3).
- FTIR reports stay excluded in ingestion, validation and batch runs (3.4).
- With no saved rule set, predictions equal the pre-change predictions, except for default corrections accepted under E.4 (3.5).
- PDF, DOCX and Word-converted DOC extraction (`services/eds/extractor.py`, `backend/ingestion/*`) is unchanged (3.6).
- History, reports, feedback, knowledge-editing and user-account functions and their stored rows are unchanged. History tables get no new columns (3.7).
- The 177 currently passing tests keep passing. The 159 legacy tests stay skipped by default (3.8).
- `crin_sites.csv`, `crin_spectra.jsonl`, `crin_historic_model.json` and `crin_validation.json` are read, not regenerated (3.9).

**Scope:**
All inputs that do NOT match the bug condition should be completely unaffected by this fix. This includes:
- CRIN analyses with no saved rule set: same `particles`, headline, `candidateComponents` and confidence values.
- CRI analyses with no saved rule set: same family decision, `familyCode`, `compatibility` and caveats. Component ordering changes only if the E.4 correction for CRI is accepted (see C.6 and the open decisions at the end of this document).
- File extraction requests (`/api/extract`, `/api/crin/extract`).
- Knowledge, gates, history, users, reports and feedback API calls.

## Hypothesized Root Cause

1. **No CRI dataset pipeline**: The CRIN pipeline (`build_crin_historic_dataset.py` → `build_crin_historic_model.py` → `evaluate_crin_historic.py`) was never mirrored for CRI. `data_prep/phase1_prepare.py` reads `data/primary/EDS_Internal_Report_Particle_Dataset.xlsx`, which is not on disk. That script also quarantines all spectra ("sheet headers misaligned") instead of repairing the `In` shift. Only 66 of 282 internal sites have usable spectra in `data_prep/out/validation_report.json`.

2. **Composition cannot separate same-steel parts**: `rule_engine/component_scoring.rank_components` scores fingerprint distance only. Within F1a (15 components) and F2 (7 components), parts made from the same steel get near-equal scores, so the order is close to arbitrary. Analysts resolve this with particle location and experience. That is exactly what `crin_engine/particle.py` encodes for CRIN with `component_priors_by_location`, but CRI has no equivalent.

3. **Rules are read from files only**: `KnowledgeBase.load()`, `crin_engine/reference_loader.load_crin_material_families()` and `particle._family_components()` read JSON files. Thresholds are module constants (`MIN_COMPATIBILITY`, `MIN_MARGIN`, `LOCATION_PRIOR_WEIGHT`, the 0.70/0.35/0.45 decision cut-offs). There is no parameter path, so user settings have nowhere to go. The existing knowledge editor (`services/knowledge/kb.save_family_customization`) writes `materials.json` in place, with no versioning and no workspace record. `rule_engine/component_scoring.score_component` calls the global `get_knowledge_base()`, so an in-memory override KB would not be seen.

4. **UI written before the particle payload**: `results.js` was built for `perSpectrum` only. The CRIN particle fields were added in `services/crin/engine.py` later. Workspace-specific URLs and storage keys were added to `analyzer.js` (`window.ANALYZE_API_URL`, `STORAGE_PREDICTION_KEY`) but not to `results.js`.

5. **Family lists built from specifications, not labels**: `material_families.json` lists components by nominal material grade. INJECTOR_BODY is nominally 42CrMo4 (CRIN-F5), but analysts write "Cr-Mn steel" for those particles. The particle model hides this because it ranks by historic priors. The rule engine and the empty-prior fallback (`_rank_components` falls back to the family list) expose it.

6. **Label text taken as ground truth**: `ComponentName` in the consolidation sheets was copied from the report title or the injector-source cell. It was never checked against the measured chemistry.

7. **Tests use the production DB path**: There is no `pytest.ini` and no `pytest-django`. Every test module calls `django.setup()` and uses the real databases. `database.get_connection()` hard-codes `REPO_ROOT / "spectral_lab.db"`, so even with test databases, `run_prediction` would write to the production file.

## Correctness Properties

Property 1: Bug Condition - Defective inputs get validated, rule-driven, renderable results

_For any_ input where the bug condition holds (isBugCondition returns true), the fixed system SHALL produce the behaviour given by `expectedBehavior`:
- a grouped-CV CRI validation report, with partial status when inputs are missing
- repaired or excluded CRI source rows, each with a reason
- predictions that follow the saved, validated rule set and record its id, version and engine
- a particle panel with "not available" for missing fields and no JavaScript error
- a per-rule validation report with mismatch flags
- a batch workbook with the seven required sheets
- migrated test databases

**Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 2.14, 2.15, 2.16**

Property 2: Preservation - Default-path behaviour is unchanged

_For any_ input where the bug condition does NOT hold (isBugCondition returns false), the fixed function SHALL produce the same result as the original function. This preserves default CRIN and CRI predictions, extraction output, history/report/feedback/user storage, FTIR exclusion and every API field that `results.js` and `analyzer.js` consume. The only exception is a default rule correction accepted under requirements 2.10–2.12.

**Validates: Requirements 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9**

Property 3: Bug Condition - Rule settings validation

_For any_ submitted settings document, the validator SHALL accept it if and only if every field satisfies the schema in C.2:
- min ≤ max
- wt% in [0, 100]
- known element and component ids
- probabilities and weights in their stated ranges
- at least one enabled family

A rejected document SHALL return one error per invalid field (with `field`, `code` and `message`) and SHALL NOT change the active rule set.

**Validates: Requirements 2.6**

Property 4: Bug Condition - Overrides are applied in memory and recorded

_For any_ valid rule set R and any spectrum list S, `predict(S, R)` SHALL:
- not modify any shipped knowledge file (byte-identical before and after)
- report only families enabled in R
- report candidate components drawn only from R's component lists for the reported family (supported tier first, then low-prior tier)
- return `ruleSet = {workspace, id, version, checksum}` and `predictionEngine` equal to R's engine

**Validates: Requirements 2.5, 2.7**

Property 5: Bug Condition - CRI source-row cleaning is total and conservative

_For any_ CRI source row, the cleaner SHALL put the row in exactly one of these outcomes: `kept`, `repaired:<reason>` or `excluded:<reason>`. A repaired spectrum SHALL have element values that sum to 100 ± 2 wt% and an empty `In` column. No text field SHALL keep a non-printable or garbage-token run. Counts per outcome SHALL appear in the build log.

**Validates: Requirements 2.3, 2.4**

Property 6: Bug Condition - Particle payload rendering never throws

_For any_ CRIN result payload in which any subset of `particles`, `particles[i].*`, `candidateComponents[j].notes`, `candidateComponents[j].basis`, `predictionModel`, `predictionEngine` and `ruleEngine` is missing, null, empty or of the wrong primitive type, `renderParticlePanelHtml(payload)` SHALL return a string without throwing. Every missing value SHALL render as "not available".

**Validates: Requirements 2.8, 2.9**

Property 7: Bug Condition - Grouped splits never leak complaints

_For any_ dataset and fold count k ≥ 2, the CRI and CRIN evaluation harnesses and the batch run SHALL assign every particle of one complaint id to the same fold. No complaint id SHALL appear in both the fitting set and the test set of any fold.

**Validates: Requirements 2.1, 2.14**

Property 8: Preservation - Confidence below 1.0 and abstention kept

_For any_ spectrum list and any valid rule set, no field named `confidence`, `compatibility`, `probability` or `share` anywhere in the CRI or CRIN result payload SHALL be ≥ 1.0. The same applies to any field ending in `Pct` (≥ 100). Inputs with no metallic signal SHALL keep an abstaining decision.

**Validates: Requirements 3.3**

Property 9: Bug Condition - Family component lists follow support

_For any_ family after the accepted E.4 corrections:
- each listed component in the supported tier SHALL have historic support ≥ `MIN_SUPPORT`, or be marked `analyst_confirmed_spec`
- the supported tier SHALL be in non-increasing order of historic support
- every component with support ≥ `MIN_SUPPORT` and co-listing share ≥ `MIN_SHARE` SHALL be listed
- rows flagged as label/chemistry mismatches SHALL NOT contribute to these counts

**Validates: Requirements 2.10, 2.11, 2.12, 2.13**

Property 10: Preservation - CRIN CV metrics floor

_For any_ run of the CRIN complaint-grouped 5-fold CV on the baseline artifacts with default rule settings, the result SHALL have family_acc ≥ 0.896, comp_hit@1 ≥ 0.8696, comp_hit@3 ≥ 0.9231 and comp_first@1 ≥ 0.8395.

**Validates: Requirements 3.1, 3.9**

Property 11: Preservation - API contract superset

_For any_ request to `/api/analyze`, `/api/predict-spectrum`, `/api/crin/analyze` or `/api/crin/predict-spectrum`, the fixed response's key set (recursively, for the keys in the contract snapshot) SHALL be a superset of the original key set. Each shared key SHALL have the same JSON type.

**Validates: Requirements 3.2**

Property 12: Preservation - FTIR exclusion

_For any_ report, source row or batch input identified as FTIR (header text, file name or FTIR result tables without EDS spectrum tables), the system SHALL exclude it from datasets, validation, rule validation and batch workbooks, and SHALL list it as `excluded:ftir`.

**Validates: Requirements 3.4**

Property 13: Preservation - Defaults reproduce baseline predictions

_For any_ spectrum list, the prediction made with no saved rule set SHALL equal the prediction made with the shipped-defaults rule set (`version 0`). Both SHALL equal the original function's prediction on every field except the `ruleSet`/`predictionEngine` additions and the components affected by accepted E.4 corrections.

**Validates: Requirements 3.5, 3.7**

**Expected behaviour (pseudocode):**
```
FUNCTION expectedBehavior(input, result)
  CASE input.kind OF
    CRI_VALIDATION:
      RETURN result.report.split = 'complaint_grouped'
             AND result.report HAS family_acc, comp_hit@1, comp_hit@3, per_component_recall
             AND (missingRawInputs() = {} OR (result.report.status = 'partial'
                                               AND result.report.missing_inputs != {}))
    CRI_PARTICLE:
      RETURN n_eval(c) < MIN_EVAL_SUPPORT  -> result.metric(c) = 'insufficient data'
             ELSE hit3_fixed(c) > hit3_baseline(c) AND hit3_fixed(all) >= 0.95 *
             // * if the grouped baseline itself is < 0.95, see Open decisions
    CRI_SOURCE_ROW:
      RETURN result.outcome IN {kept, repaired:*, excluded:*} AND result.reason != ''
    RULE_EDIT:
      RETURN (valid(input.payload) AND activeRuleSet().version = prev.version + 1
              AND nextPrediction().ruleSet.version = activeRuleSet().version)
          OR (NOT valid(input.payload) AND result.status = 400
              AND result.errors[*].field != '' AND activeRuleSet() = prev)
    RESULT_RENDER:
      RETURN noJsException AND FOR EACH p IN particles:
             shows(p.materialFamily | 'not available') AND shows(p.candidateComponents[*].notes|basis)
             AND shows(p.decision) AND shows(predictionModel) AND shows(ruleEngine | 'not available')
    PAGE_LOAD:
      RETURN http200 AND noConsoleError AND allLinksResolve AND linksStayInWorkspace
    FAMILY_RULE:
      RETURN ruleValidationRow(family) HAS support, precision, recall, hit_rate, action, evidence
    LABELLED_ROW:
      RETURN row IN flaggedRows AND row NOT IN pruningEvidence
    BATCH_RUN:
      RETURN workbook.sheets = [Summary, Particles, Family_Metrics, Component_Metrics,
                                Rule_Validation, Confusion, Excluded_Flagged]
             AND NOT EXISTS ftir row IN workbook.Particles
    TEST_RUN:
      RETURN no 'no such table' failure
  END CASE
END FUNCTION
```

## Fix Implementation

### Changes Required

Assuming our root cause analysis is correct, the changes are grouped by area. New modules follow the existing style: stdlib plus pandas/openpyxl where these are already dependencies, type hints, and a module docstring that explains why.

---

### A. CRI historic dataset and evaluation harness (2.1, 2.3, 2.4)

**A.1 Input discovery: `training/build_cri_historic_dataset.py` (new)**

The script checks these sources in order and records each outcome in `data/historic/cri_build_log.json` under `inputs`:

1. **Raw reports.** It looks in `data/cri_reports_raw/CRI/**/*.doc|docx`, in `data/reports/*CRI.I*.{docx,pdf}`, and in any path passed with `--raw <dir>` (repeatable).
   - `.doc` files are converted with the existing `training/convert_doc_to_docx.ps1 -Src data\cri_reports_raw -Dst data\cri_reports_docx` (Word COM; `pywin32` is already in the requirements).
   - `.docx` files are parsed with `training/crin_report_parser.parse_report`. That parser is template-generic: it classifies spectrum, particle-details and single tables. A small adapter, `training/cri_report_parser.py`, maps CRI label cells, which use the same row names ("Chemistry", "Probable injector source"), and CRI complaint ids.
   - `.pdf` files go through `services/eds/extractor.py` (PyMuPDF), which the analyzer already uses.
   - The 2 CRI reports in the CRIN corpus are found by file name (`CRI.I.24-16`, `CRI.I.24-70`) and read from `data/crin_reports_docx` without moving them, so the CRIN artifacts are untouched (3.9).
2. **Tabular fallback.** It looks for `data/primary/EDS_Internal_Report_Particle_Dataset.{xlsx,csv}` (the path `data_prep/phase1_prepare.py` and `isp/pipeline.py` already expect) and for any `--table <file>` paths.
   - The implementation task copies `C:\Users\A\Downloads\EDS_Internal_Report_Particle_Dataset(2).csv` to `data/primary/EDS_Internal_Report_Particle_Dataset.csv`. It does not hard-code the Downloads path.
   - `eds_spectra_clean(1).csv` (long format) is an optional second table, passed with `--table`. Its spectra are joined to sites by `(source_file, site_index)` and de-duplicated by spectrum signature.
3. **Missing-input statement.** For each `source_file` in the table without a matching raw report, it adds an entry to `missing_inputs.raw_reports`. If any are missing, the build log sets `"status": "partial"` with the message "CRI validation uses tabular rows for N of M complaints; raw reports missing for: …; please supply the CRI report folder (e.g. the `CRI/0 Km`, `CRI/Field`, `CRI/0 Km/Direct` tree) to complete validation". No label is invented. A raw report always wins over a tabular row for the same complaint.

**A.2 Cleaning rules: `training/cri_row_cleaner.py` (new, pure functions)**

| Rule | Detection | Action | Outcome code |
|---|---|---|---|
| FTIR | File name, header or label contains `FTIR` (same regex as `build_crin_historic_dataset._FTIR_RESULT`) | Drop the row | `excluded:ftir` |
| Binary garbage in a text field | More than 15% of characters are outside printable ASCII and common Latin-1 symbols (`%`, `µ`, `°`, `–`), OR any char in `\x00-\x08\x0e-\x1f`, OR the token `[pic]`, OR a run of ≥ 6 consecutive characters from `„¤¦¼¾ÀæèêìþñãÑÉÅÁ½¶¬Ž}` | Blank that field and keep the row. If the blanked field is `probable_injector_source`, the row stays as an unlabelled particle (`kept:label_dropped_garbage`). | `repaired:garbage_field:<name>` |
| Aligned spectrum | `In` empty | Drop the `In` key | `kept` |
| Column shift by one | `In` non-empty, AND the last non-empty value in header order is within 100 ± 0.6, AND the sum of the other values is within 100 ± 2.0 | Shift values left by one header position (`In→C`, `C→O`, …). The trailing ≈100 becomes `Total` and is dropped. | `repaired:column_shift` |
| Ambiguous shift | `In` non-empty and the shift test fails | Drop the spectrum | `excluded:column_shift_ambiguous` |
| Zero spectrum | All element values empty or 0, or sum < 1.0 wt% | Drop the spectrum | `excluded:zero_spectrum` |
| Out-of-range value | Any value < 0 or > 100 after repair | Drop the spectrum | `excluded:value_out_of_range` |
| No spectra left | The site has 0 spectra after cleaning | Keep the site for label statistics only | `kept:no_spectra` |
| Duplicate particle | Same spectrum signature (sha1 of sorted values) as an earlier site | Drop the row | `excluded:duplicate` |

The cleaner returns `(clean_row, outcome, reasons[])`. The build log totals outcomes by code, which gives the repaired and excluded counts with reasons that 2.3 asks for.

**A.3 Labels: `rule_engine/historic_labels.py` (new, CRI vocabulary)**

- `parse_cri_component_sources(text)` uses the INTERNAL patterns already in `data_prep/phase1_prepare.py` and `data_prep/out/component_registry_draft.json`. It maps to the CRI fingerprint ids in `rule_engine/knowledge/component_fingerprints.json` (`CRI_INJECTOR_BODY`, `ARMATURE_PLATE`, `ARMATURE_GUIDE`, `BALL_GUIDE`, `VFK_SHIM`, `DFK_SHIM`, `IC_STUD`, `NR_NUT`, `MAGNET_CORE`, …).
  - "NHB" and "Body" map to `CRI_INJECTOR_BODY` only where the draft registry's open question is resolved. Until then they are recorded as `uncertain` and still count for hit@k.
  - Unknown tokens are kept in `components_unresolved`, so no row is silently re-labelled.
- `normalize_cri_chemistry(text)` maps to CRI family ids (`F1a`, `F1b`, `F1c`, `F2`, `F3`, `F4`, `F5`, `F6a`, `F6b`, `F7`, `F8a`, `F8b`, `EXTERNAL`, `ORGANIC`) with an ordered regex table, like `crin_engine/historic_labels.CHEMISTRY_RULES`.
- `cri_complaint_id(name, header)` returns `CRI.I.<yy>-<nn>` or `CRI.Z.<yy>-<nn>`, falling back to `report_no` and then `UNK:<file>`.
- Outputs: `data/historic/cri_sites.csv`, `cri_spectra.jsonl` and `cri_build_log.json`. These use the same column layout as the CRIN files, plus `source_kind` (`raw_docx` | `raw_pdf` | `table`) and `clean_outcome`.

**A.4 Evaluation: `training/evaluate_cri_historic.py` (new)**

- This mirrors `training/evaluate_crin_historic.py`. The `score()` function is shared by moving it unchanged into `training/historic_metrics.py` and re-exporting it from `evaluate_crin_historic.py`, so CRIN imports stay valid.
- Splits: `fold_of(report_id, k) = md5(report_id) % k`, the CRIN function, reused unchanged.
- Engines evaluated:
  - `rule_engine`: `run_prediction` family + `rank_components`, pooled per particle
  - `historic_model`: B.1
  - `combined`: B.2
- The CRI rule KB (`materials.json`, `component_fingerprints.json`) comes from the component reference workbook (EDS Consolidation), not from complaint data, so it is used as a fixed reference. The harness checks this by hashing every reference spectrum signature available in the knowledge files against the evaluation spectra. Any overlap is reported in `leakage_check`, and the affected particles are excluded from the test folds.
- Metrics per particle:
  - `family_acc`, `family_abstain_rate`, `comp_hit@1`, `comp_hit@3`, `comp_first@1`
  - `per_family`, `per_first_component` and `per_component_recall` (`n`, `hit@1`, `hit@3`), with components below `MIN_EVAL_SUPPORT = 5` reported as `"insufficient data (n=…)"`
  - `confusion`
- Output: `data/historic/cri_validation.json`, with `status` (`complete` | `partial`), `missing_inputs`, `clean_counts` and a `baseline` block. The baseline is the unfixed rule engine under the same folds. It is the reference for 2.2.
- The 5 on-disk raw reports (complaints 26-96, 26-108, 26-130, 26-146, 26-189) are additionally scored as a raw-report hold-out set. These complaints are later than those in the table, so they are never in a training fold.

---

### B. Weak CRI components (2.2)

**B.1 CRI particle model: `rule_engine/historic_particle.py` (new) and `rule_engine/knowledge/cri_historic_model.json`**

- **Shape.** This is the CRIN model applied to CRI vocabulary. It imports the generic helpers from `crin_engine/particle.py` (`spectrum_features`, `_quantile`, `_robust`, `_class_score`) instead of copying them. `crin_engine/particle.py` itself is not modified.
- **Classes.** One per CRI family id (from A.3). Prototypes are per-particle medians of metallic spectra. Rule-band prototypes from `materials.json` (`elements[*].band_wt`, `mean_wt`) are added for classes with fewer than `MIN_PARTICLES_DATA = 15` particles.
- **Component priors.**
  - Rank-weighted (`1/(1+0.6·rank)`) per class and per `(class, location)`, where location is normalised by a CRI location table: Z hole, NB seat, IC stud, armature plate / AH plate, VFK spring, magnet group, valve piece, bar filter, O-ring and other.
  - "AH plate", "armature plate", "VFK spring", "Z hole" and "IC stud" carry most of the information that separates Armature Plate, Armature Guide, VFK Shim and Injector Body.
  - Location comes from the `location` column, or failing that from the report title (`... Particle on AH. Plate ...`). Both are known before prediction, because the user enters `particle_location` in the analyzer. This is the same input the CRIN model uses.
- **Fallback.** When a `(class, location)` prior has fewer than 5 pseudo-counts, it blends with the class prior using the CRIN formula `w = lt/(lt+5)`.
- **Fit.** `training/build_cri_historic_model.py` (new) fits on all particles and writes the model. Its `cross_validate()` uses the same folds as A.4.

**B.2 Combined engine for CRI (in `services/prediction/engine.py`)**

- The family decision stays the rule engine's (`predict_particle` / `predict_spectrum`). The 91% family accuracy and the abstention logic are therefore unchanged.
- Components:
  1. Candidates = the rule-engine family's components that pass the fingerprint gate (`compatibility ≥ 0.15`, the existing `MIN_COMPATIBILITY`).
  2. Score = `α·historic_share(c | family, location) + (1−α)·fingerprint_compatibility(c)`, where α is a rule-set field (`component_prior_weight`, default fitted in CV from {0.0, 0.25, 0.5, 0.75}).
  3. Components with no historic support keep their fingerprint score and are marked `basis: "fingerprint only (no historic cases)"`.
- New fields added to each candidate: `basis`, `historicSupport`, `share`. Existing fields (`confidence`, `compatibility`, `notes`, …) keep their meaning. `confidence` stays the fingerprint compatibility percentage, so the UI meaning does not change.
- A new top-level block `historicParticle` (CRI) is added, analogous to CRIN `particles`, for the UI panel.

**B.3 Acceptance rule (decided by data, not assumed)**

- `training/evaluate_cri_historic.py --compare` runs the three engines on the same folds.
- The default CRI engine becomes `combined` only if two conditions hold. First, hit@3 for each of CRI_INJECTOR_BODY, ARMATURE_PLATE, ARMATURE_GUIDE and VFK_SHIM is above its grouped `rule_engine` baseline, or the component is reported as insufficient data. Second, overall hit@3 is ≥ 0.95 and not below the grouped baseline.
- Otherwise the default stays `rule_engine` and the comparison is reported. This keeps 3.5 intact unless the correction is justified under 2.10.

---

### C. Rule customization (2.5, 2.6, 2.7)

**C.1 Data model: `apps/rules/models.py` (new abstract base) and two concrete models**

```python
class AbstractPredictionRuleSet(models.Model):
    version        = models.PositiveIntegerField()           # 1, 2, 3 ... per workspace; 0 = shipped defaults (virtual)
    name           = models.CharField(max_length=128, blank=True)
    engine         = models.CharField(max_length=24)         # rule_engine | historic_model | combined
    overrides_json = models.TextField()                      # sparse overrides, schema C.2
    checksum       = models.CharField(max_length=64)         # sha256 of canonical overrides + defaults checksum
    defaults_checksum = models.CharField(max_length=64)      # sha256 of shipped knowledge files used
    is_active      = models.BooleanField(default=False)
    is_reset       = models.BooleanField(default=False)      # created by "reset to defaults"
    parent_version = models.PositiveIntegerField(null=True)
    created_at     = models.CharField(max_length=32)         # same string timestamp style as history tables
    created_by     = models.CharField(max_length=128, blank=True)
    notes          = models.TextField(blank=True)
    class Meta:
        abstract = True
        ordering = ['-version']
```

- `CRIRuleSet` lives in the new app `apps/rules` (`app_label='rules'`, table `cri_rule_sets`, managed, with `migrations/0001_initial.py`). The router sends it to `default` because `rules` is not in `CRIN_APPS`.
- `CRINRuleSet` lives in `apps/crin/models.py` (table `crin_rule_sets`) with `apps/crin/migrations/0002_crinrulesets.py`. The router sends it to `crin`. No cross-database relation is involved.
- The Django model is named `*RuleSet` to avoid `rule_engine.models.RuleSet`, the dataclass of the retired engine.
- Rows are immutable. Saving creates `version = max + 1` and moves `is_active` in one `transaction.atomic(using=<db>)`. A partial unique constraint (`is_active=True`) allows one active row per table.
- "Reset to defaults" creates a new version with `overrides_json = "{}"`, `engine = <shipped default>` and `is_reset = True`, so the history is kept. `activate(version)` re-activates an older version.
- Migration safety: back up the databases first. The `migrate` command for `rules` (default) and `crin 0002` only creates new tables and does not touch existing ones (3.7).

**C.2 Overridable settings, JSON schema v1** (`apps/rules/schema.py`, with `RULESET_SCHEMA` as a JSON-Schema dict shown in the UI and `validate_overrides()`)

```json
{
  "schema_version": 1,
  "engine": "combined",                          // enum: rule_engine | historic_model | combined
  "families": {
    "<family_id>": {                             // must exist in the workspace's shipped families
      "enabled": true,                           // bool
      "element_bands": {                         // CRI: maps to elements[el].band_wt; CRIN: element_bands[el]
        "<El>": {"min": 0.6, "max": 2.2, "required": true}   // 0 <= min <= max <= 100; El in known elements
      },
      "components": ["INJECTOR_BODY", "MAGNET_SLEEVE"],     // ordered supported tier; known component ids; no duplicates
      "low_prior_components": ["MAGNET_HOUSING"]            // disjoint from components
    }
  },
  "location_prior_weight": 0.5,                  // CRIN particle exponent / CRI historic blend; float in [0, 2]
  "component_prior_weight": 0.5,                 // CRI combined alpha; float in [0, 1]
  "abstention": {
    "crin": {"identified_min_p": 0.70, "identified_min_margin": 0.35,
             "ambiguous_min_p": 0.45, "ood_l1_pct": 12.0},
    "cri":  {"min_compatibility": 0.15, "min_margin": 0.15, "min_evidence": 0.5,
             "component_min_compatibility": 0.30, "component_min_margin": 0.10}
  }
}
```

Field rules (each failure gives one error object `{"field": "<json path>", "code": "<code>", "message": "<human text>"}`):

| Field | Constraint | Code |
|---|---|---|
| `engine` | One of the 3 values | `invalid_choice` |
| `families` keys | Known family id for the workspace | `unknown_family` |
| `element_bands` keys | In the known elements (union of `rule_engine/elements.py` symbols and the elements in the workspace knowledge files) | `unknown_element` |
| `min`, `max` | Numbers, 0 ≤ v ≤ 100 | `out_of_range` |
| `min`/`max` | `min ≤ max` | `min_gt_max` |
| `components`, `low_prior_components` | Known component ids (CRI: `component_fingerprints.json`; CRIN: `injector_components.json`, plus `NO_INJECTOR_SOURCE`) | `unknown_component` |
| Component lists | No duplicates, and the two tiers are disjoint | `duplicate_component` |
| Probabilities (`*_min_p`, `min_compatibility`, `min_margin`, `min_evidence`, `component_*`, `component_prior_weight`) | Number in [0, 1] | `probability_out_of_range` |
| `identified_min_p` vs `ambiguous_min_p` | `ambiguous_min_p ≤ identified_min_p` | `threshold_order` |
| `location_prior_weight` | Number in [0, 2] | `out_of_range` |
| `ood_l1_pct` | Number in (0, 100] | `out_of_range` |
| Effective enabled families | At least 1 | `empty_rule_set` |
| Effective KB | CRI: `rule_engine.validator.validate_knowledge_base(effective)` passes | `knowledge_invalid` (issues listed) |
| Unknown keys anywhere | Rejected | `unknown_field` |

The values are type-checked before any range check, so a string `"abc"` gives `invalid_type`, not a crash.

**C.3 Service: `services/rules/ruleset.py` (new)**

- `get_active_ruleset(workspace) -> EffectiveRules`. It reads the active row from the workspace database. If the database has no row or the table is missing (fresh install), it returns the virtual version 0 = shipped defaults.
- `EffectiveRules` is a frozen dataclass with `workspace`, `id`, `version`, `checksum`, `engine`, `overrides` and `meta()`.
- Results are cached per `(workspace, checksum)` in a small LRU cache, which is cleared on save, reset and activate.
- `build_cri_kb(rules) -> KnowledgeBase`:
  1. `copy.deepcopy` of the parsed `materials.json` (read once, cached)
  2. drop disabled families
  3. replace `band_wt` and `required` for overridden elements
  4. set `components` to the supported tier plus the low-prior tier, recording the tier in `components_tier`
  5. validate
  6. `KnowledgeBase(data)`
  Nothing is written to disk.
- `build_crin_families(rules) -> dict` does the same on `material_families.json`.
- `cri_scoring_params(rules)` and `crin_particle_params(rules)` return frozen dataclasses with the thresholds.
- `save_ruleset(workspace, payload, user)` validates, then creates the row in `transaction.atomic(using=db)` and returns the meta. `reset_ruleset(workspace)` and `activate(workspace, version)` work the same way.
- `defaults_checksum()` is the sha256 of the shipped knowledge files. It is recorded so a result can be traced even after a shipped default changes.

**C.4 How the engines consume overrides (no module globals mutated, no file writes)**

| Module | Change |
|---|---|
| `rule_engine/scoring.py` | Add `@dataclass(frozen=True) ScoringParams` with defaults equal to the current constants (`K_HARD`, `FOREIGN_ELEMENT_MAX_PCT`, `MIN_ALLOY_SIGNAL_PCT`, `MIN_EVIDENCE`, `MIN_COMPATIBILITY`, `MIN_MARGIN`, `MAX_COMPATIBILITY`). `score_family`, `predict_spectrum` and `predict_particle` get an optional `params: ScoringParams = DEFAULT_PARAMS` and read thresholds from it. The module constants stay as the defaults, so existing callers and tests are unaffected. `MAX_COMPATIBILITY` is not overridable, so it stays at 0.95 (3.3). |
| `rule_engine/component_scoring.py` | `score_component(spectrum, fingerprint, kb=None)` and `rank_components(..., kb=None, allowed_ids=None)`. `kb` replaces the global `get_knowledge_base()` lookup for discriminators. `allowed_ids` restricts candidates to the rule set's component lists, with the low-prior tier ranked after the supported tier. `decide_component` already takes thresholds as arguments. |
| `services/prediction/engine.py` | `run_prediction(..., ruleset=None)` and `predict_single_spectrum_full(..., ruleset=None)`. When `ruleset` is None they call `get_active_ruleset('cri')`. They pass `kb=build_cri_kb(rules)`, `params` and `allowed_ids`, filter ISP candidates to the enabled families' components, and select the engine (B.2). |
| `crin_engine/particle.py` | `predict_crin_particle(spectra, location_hint=None, model=None, params=None)`. `CrinParticleParams` holds `location_prior_weight`, the decision thresholds, `ood_l1_pct`, `enabled_classes` (derived from enabled family codes; EXTERNAL classes always on) and `family_components` (tiered lists). `_location_prior` and `_rank_components` take the values as arguments, defaulting to the current constants. With `params=None` the code path is identical to today's, which protects 3.1. |
| `crin_engine/scoring.py` / `material_families.py` | `predict_crin_spectrum(raw_values, location_hint=None, families=None, params=None)`, where `families` defaults to `load_crin_material_families()`. Component candidates are filtered to the family's tiered list. |
| `services/crin/engine.py` | `run_crin_prediction(..., ruleset=None)` resolves the active CRIN rule set, passes the overrides, and implements the engine choice in C.6. |
| `training/*` | The evaluation harnesses accept `--ruleset <file.json>` so a candidate rule set can be scored before it is saved. |

**C.5 Recording in results and history (no schema change to history tables)**

- New payload keys are added alongside the existing ones in both services:
  - `ruleSet: {"workspace": "crin", "id": 7, "version": 3, "checksum": "…", "defaultsChecksum": "…", "isDefault": false}`
  - `predictionEngine: {"id": "combined", "label": "Historic particle model with rule-engine fallback"}`
- These keys are stored inside `full_result_json` of `analysis_history` (CRI) and `crin_analysis_history` (CRIN), which already store the whole payload. This meets 2.7 without changing stored columns (3.7).
- `predictionModel` keeps its current string values (`"historic_particle_model"`, `"rule_engine (historic model abstained)"`) for 3.2.
- The CRI audit log (`log_event`) and the CRIN audit log details get `rule_set_version` and `engine`.

**C.6 Engine semantics**

| Workspace | `rule_engine` | `historic_model` | `combined` |
|---|---|---|---|
| CRIN | Spectrum-level headline only; `particles` still computed and shown as information | Particle-model headline; an abstention stays the headline | **Current default behaviour**: particle-model headline, with a rule-engine headline when the particle model abstains (`services/crin/engine.py` today) |
| CRI | **Current behaviour** | CRI particle model (B.1) for family and components | Rule-engine family with historic re-ranking of components (B.2) |

Shipped defaults: CRIN = `combined`, so the behaviour equals today's (3.1, 3.5). CRI = `rule_engine`, unless B.3 accepts `combined`.

**C.7 API endpoints** (JSON. CSRF is enforced on the rule endpoints, unlike the existing `csrf_exempt` APIs, because these change predictions for every user. `results.js` and `analyzer.js` already send `X-CSRFToken` via `getCSRFToken()`.)

| Method and path (CRI) | CRIN equivalent | Purpose |
|---|---|---|
| `GET /api/rules/settings` | `GET /api/crin/rules/settings` | Active meta, effective settings, sparse overrides, shipped defaults, schema |
| `POST /api/rules/settings/validate` | `…/crin/rules/settings/validate` | Dry run: `200 {"valid": true}` or `400 {"valid": false, "errors": [...]}` |
| `POST /api/rules/settings` | `…/crin/rules/settings` | Save a new version: `201 {ruleSet meta}` or `400 {errors}` |
| `POST /api/rules/settings/reset` | `…/crin/rules/settings/reset` | New version with defaults: `201` |
| `GET /api/rules/settings/versions` | `…/crin/rules/settings/versions` | Version list |
| `POST /api/rules/settings/versions/<v>/activate` | `…/crin/rules/settings/versions/<v>/activate` | Re-activate a version |

Views live in `apps/rules/views.py`. One class is parameterised by `workspace`, and the routes are added to `config/urls.py` and `apps/crin/api_urls.py`. The request body is limited to 256 KB and parsed with `json.loads` inside a try block, so a malformed body returns 400.

**C.8 Settings UI pages**

- CRI: `/settings/rules/`, a new route. The existing `/settings/` (currently `users_view`) gets a "Prediction rules" link.
- CRIN: `/crin/settings/rules/`. `templates/crin/settings.html` links to it.
- Shared template `templates/rules/settings.html` (extends `base.html` with `current_module`) and `static/js/rules_settings.js`. The page has these sections:
  - engine radio
  - family table (enable toggle, component tier editor with reorder, element band min/max inputs)
  - location and component prior sliders
  - abstention thresholds
  - "Validate", "Save as new version", "Reset to defaults"
  - version history with "Activate"
  - an "effective vs default" diff view
- Field errors from the API are shown next to the input whose `data-field` equals the error `field`. The page uses workspace URLs from `window.RULES_API_URL`, so it never posts across workspaces.

---

### D. UI fixes (2.8, 2.9)

**D.1 Particle panel**

- New file `static/js/particle_panel.js`. It exposes the pure functions `renderParticlePanelHtml(payload)` and `notAvailable(v)`. When loaded by Node it exports them with `module.exports`, so they can be tested.
- It is loaded before `results.js` in `templates/crin/results.html` and `templates/crin/history.html`, and in the CRI templates for `historicParticle`.
- For each particle it renders:
  - `siteName`, `spectrumIndices`
  - `decision` badge (identified / ambiguous / unknown / insufficient_data), with abstention text from `reason`
  - `materialFamily`, `familyCode`, `gradeHint`, `confidencePct`, `isExternal`
  - `alternatives` (label, probability)
  - ranked `candidateComponents` with `name`, `compatibilityPct`, `notes` and `basis`. `basis` is new and comes from `_particle_component_candidates` as `c["basis"]`, while `notes` keeps today's value.
  - `historicParticles`
  - `medianMetalBasis`
- Report level: `predictionModel` (string), `predictionEngine.label`, `ruleSet.version`, and a collapsible `ruleEngine` block (decision, materialFamily, familyCode, primary_component, candidateComponents).
- `notAvailable(v)` returns the text "not available" for `undefined`, `null`, `""`, `[]` and `{}`, and for `NaN` numbers. All text goes through `escapeHtml`. Non-array `candidateComponents` are treated as `[]`.
- `renderAllResultsPage()` in `results.js` calls `renderParticlePanel()` into a new container `#particle-panel` (added to both results templates). The call is wrapped in `try/catch`, which logs the error and shows "Particle analysis not available", so a malformed payload cannot blank the page.
- `services/crin/engine.py`: `_particle_component_candidates` adds `"basis": c.get("basis")` (additive). `ruleEngine` is also included when particles exist but the historic model abstained, which is additive and so far missing on that path.

**D.2 Workspace isolation defects found**

| # | Location | Defect | Fix |
|---|---|---|---|
| UI-1 | `static/js/results.js` L53, L80; `static/js/analyzer.js` L802 | One shared `DHATU_LATEST_PREDICTION` key, so a CRIN result appears on the CRI results page and vice versa | `results.js` uses `window.STORAGE_PREDICTION_KEY \|\| 'DHATU_LATEST_PREDICTION'` for read and write. `templates/crin/results.html` sets `STORAGE_PREDICTION_KEY = "dhatu_bodh_crin_prediction_result"` (already used by `crin/analyzer.html` and `crin/history.html`). `analyzer.js` mirrors to the common key only when `STORAGE_PREDICTION_KEY` is unset (CRI). |
| UI-2 | `results.js` L910 | `repredictAllSpectra` posts to `/api/analyze` in both workspaces | Use `window.ANALYZE_API_URL \|\| '/api/analyze'`. `templates/crin/results.html` sets `ANALYZE_API_URL = "{% url 'crin_api:api_crin_analyze' %}"`. The request body adds `case_info.particle_location` from `reportPredictionState.location`. |
| UI-3 | `results.js` | No particle rendering | D.1 |
| UI-4 | `apps/crin/views.py` `_reconstruct_full_result_from_crin_history` | Calls `predict_single_crin_spectrum_full` with keyword arguments that do not exist; the TypeError is swallowed, so legacy records vanish from history | Call it with `(spec=comp, spec_index=1, meta={...}, location_hint=rec.particle_location or '')`. Replace the bare `except: pass` in `crin_history_view` with `logger.warning` plus a placeholder payload, so the record still lists. |
| UI-5 | `static/js/main.js` L120, L140; `templates/base.html` `triggerGlobalSearch` | "New analysis" goes to `/` and search goes to `/knowledge/`, even from `/crin/...` | Use `window.WORKSPACE_HOME_URL`, `WORKSPACE_ANALYZER_URL` and `WORKSPACE_KNOWLEDGE_URL`, set in `base.html` from `current_module` with `{% url %}` |
| UI-6 | `apps/crin/views.py` `crin_dashboard_view` | Hard-coded `families_count: 13` and `total_reference_spectra: 858` | Compute from `load_crin_material_families()` and the components' `sample_count` |
| UI-7 | `config/urls.py` | `gates/<fid>/` registered twice under 2 names | Keep one path. Keep both names through a second `path` only if templates use both, after checking with grep. |
| UI-8 | `apps/knowledge/views.py` `customize_component_api` | Defined but not routed | Route it if `knowledge.js` calls it; otherwise list it as dead code. The implementation must verify which. |

The smoke tests (Integration Tests) may find more defects. Each one is appended to `docs/ui_review.md` with route, symptom, cause and fix, which is the list 2.9 asks for.

---

### E. Rule validation and family → component corrections (2.10–2.13)

**E.1 Script: `training/validate_rules.py --workspace cri|crin|both`**

- Inputs: the historic sites and spectra (CRIN baseline artifacts; CRI from A.3) and the shipped knowledge files.
- Outputs: `data/historic/rule_validation_<ws>.json` and `docs/rule_validation_<ws>.md`.
- It reads the files only, so 3.9 holds.

**E.2 Per-family rows**

| Column | Definition |
|---|---|
| `support` | Labelled particles whose analyst chemistry maps to the family (flagged rows excluded) |
| `precision`, `recall` | Of the grouped-CV predictions (A.4 / CRIN CV) |
| `hit_rate` | Share of support particles whose median metal-basis composition lies inside every required band of the family |
| `band_agreement[el]` | Share of support particles inside `[min, max]` for each element, plus the observed q05/q50/q95 |
| `suggested_band[el]` | `[q05 − 1σ_rep, q95 + 1σ_rep]` (σ_rep = `SCALE_FLOOR`), proposed only when `band_agreement < 0.8` and support ≥ `MIN_SUPPORT` |
| `action` | `kept` / `corrected` (band or order) / `pruned` (moved to low-prior tier) / `added` |
| `evidence` | Counts plus up to 5 example complaint ids |

**E.3 Per-component rows (family × component)**

- `support`: particles in the family where the analyst lists the component, rank-weighted the same way as in `fit_model`.
- `co_listing_share`: support divided by the family's support.
- `first_listed_share`, `historic_rank` and `current_rank`.
- `analyst_confirmed_spec`: true when the component's documented material grade (`injector_components.json` `material_grade` / `family_id`, or CRI fingerprint `family_ids`) matches the family.
- Decision rules, with constants in the script:
  - `MIN_SUPPORT = 3`
  - `MIN_SHARE = 0.05`
  - `MISMATCH_P = 0.80`
- Actions:
  - **kept**: support ≥ MIN_SUPPORT, or `analyst_confirmed_spec`
  - **added**: not listed, support ≥ MIN_SUPPORT and share ≥ MIN_SHARE. This adds INJECTOR_BODY to CRIN-F4 and, if supported, to CRIN-F5. The prior comes from support.
  - **pruned → low-prior tier**: support = 0 and not `analyst_confirmed_spec`. Components are never deleted, so analysts can still see them and nothing that a specification documents is lost.
  - **corrected (order)**: supported-tier order ≠ historic order.

**E.4 Label/chemistry mismatch flags**

- A row is flagged when the analyst's first component has an expected class (from its documented grade, e.g. VALVE_PIECE → CR_BEARING) that differs from the measured class. Measured class here means the particle model's class with probability ≥ `MISMATCH_P`, or the analyst's own chemistry cell when that is present and contradicts the grade.
- Example: the `CRIN_Spectra_Consolidation.csv` rows with `ComponentName = Valve piece` are checked one by one, and those with W, Mo and V at HSS levels are flagged.
- Flagged rows are excluded from E.2/E.3 counts and listed in the report and in the `Excluded_Flagged` sheet.
- `CRIN_Spectra_Consolidation.csv` is read with `--extra-labels <file>` for the flagging analysis only. It is not merged into the CRIN training set (3.9).

**E.5 Applying corrections to shipped defaults**

- `training/validate_rules.py --write-proposal` writes `crin_engine/knowledge/family_corrections.proposed.json` and `rule_engine/knowledge/family_corrections.proposed.json`.
- `--apply` merges an approved proposal into the knowledge files:
  - `components` = supported tier, ordered
  - new `low_prior_components` list
  - new `component_priors: {cid: share}`
  - optional band corrections
- Both validators (`rule_engine/validator.py` and the CRIN loader) accept the new keys.
- `--apply` refuses to write unless the CRIN CV run after the merge meets Property 10, and the CRI grouped CV does not fall below its pre-merge value.
- The particle model ignores the family lists while historic priors exist, so CRIN CV is expected to be unchanged. The guard catches it if not.

**E.6 Ranking use**

- `crin_engine/particle._rank_components` fallback (no priors) and `crin_engine/scoring` use the supported tier first, then the low-prior tier with `basis: "low prior (no historic support)"`.
- CRI `rank_components(allowed_ids=...)` behaves the same way.

---

### F. Batch historic test and Excel export (2.14)

**F.1 Script: `training/run_historic_batch.py [--workspace both] [--folds 5] [--ruleset file] [--out outputs/]`**

- It runs grouped-CV predictions for every labelled CRI and CRIN particle. CRIN uses `cross_validate` from `build_crin_historic_model.py`; CRI uses the A.4 harness. Every particle is therefore predicted by a model that has not seen its complaint.
- FTIR rows were already excluded by the dataset builders. The batch script checks the inputs again (Property 12).
- It writes `outputs/historic_batch_<YYYYmmdd_HHMM>.xlsx` with openpyxl (already in `requirements.txt`), plus `outputs/historic_batch_latest.xlsx` as a copy.
- It is wrapped by a management command, `python manage.py run_historic_batch`, in `apps/analyzer/management/commands/`.

**F.2 Workbook sheets** (a `workspace` column on every sheet; header row frozen and auto-filtered; numeric cells formatted as numbers, not text)

| Sheet | Rows / columns |
|---|---|
| `Summary` | Per workspace: run time, engine, rule-set version/checksum, folds, particles, labelled counts, family_acc, abstain rate, hit@1, hit@3, first@1, the baseline values and the delta, data status (`complete` / `partial`) and missing inputs |
| `Particles` | `workspace, complaint_id, fold, site_key, source_file, location, n_spectra, analyst_chemistry, analyst_family, analyst_components, predicted_decision, predicted_family, predicted_confidence, predicted_top1..top3, family_correct, hit@1, hit@3, first@1, flag` |
| `Family_Metrics` | `workspace, family, support, correct, accuracy, precision, recall, abstained` |
| `Component_Metrics` | `workspace, component, n_first_listed, hit@1, hit@3, recall, status` (`ok` / `insufficient data`) |
| `Rule_Validation` | E.2 and E.3 rows: `workspace, rule_type, family, component, support, precision, recall, hit_rate, action, evidence` |
| `Confusion` | Long form `workspace, truth_family, predicted_family, count`, plus a matrix block per workspace |
| `Excluded_Flagged` | `workspace, source, row_ref, outcome` (`excluded:*`, `repaired:*`, `flag:label_chemistry_mismatch`) `, reason, details` |

**F.3 UI download**

- `GET /api/batch-report/latest` and `GET /api/crin/batch-report/latest` return `outputs/historic_batch_latest.xlsx` as a `FileResponse`. If no run has happened, they return 404 with an instruction.
- `POST /api/batch-report/run` (CSRF enforced) runs the batch synchronously under a file lock (`outputs/.batch.lock`) and returns `409` if a run is already in progress.
- If the implementation measures a run time above 60 s, the button shows the management command instead of running in the request.
- A "Download historic batch workbook" control is added to `templates/reports/index.html` and `templates/crin/reports.html`.

---

### G. Test infrastructure and review findings (2.15, 2.16)

**G.1 pytest-django**

- `requirements.txt`: add `pytest-django>=4.8` and `hypothesis>=6.100` under Testing.
- `pytest.ini` (new):
  - `DJANGO_SETTINGS_MODULE = config.settings`
  - `testpaths = tests`
  - register the `legacy` marker
  - `addopts = -p no:cacheprovider` is optional
- `config/settings.py`: add `'TEST': {'NAME': BASE_DIR / '.pytest_dbs' / 'test_spectral_lab.db'}` and `'TEST': {'NAME': BASE_DIR / '.pytest_dbs' / 'test_crin_lab.db'}`. These are file-based so that the raw `sqlite3` connections in `database.py` can open the same test database. Add `.pytest_dbs/` to `.gitignore`.
- `database.py`: `DB_PATH` is resolved per call by `_db_path()`. It returns `settings.DATABASES['default']['NAME']` when Django settings are configured; otherwise it returns `REPO_ROOT/"spectral_lab.db"`. This removes the hard-coded production path. During tests, pytest-django sets `NAME` to the test path.
- `tests/conftest.py` additions:
  - `django_db_setup` override. It calls the default setup, which creates and migrates both test databases, including `crin` and the new `rules`. Then it runs `database.init_db()` against the test default database to create the unmanaged tables (`analysis_history`, `audit_logs`, `ratio_gates`, `users`, `alloy_presets`, `reports`, `prediction_feedback`) and seeds them as in production.
  - `pytest_collection_modifyitems` adds `pytest.mark.django_db(databases=['default', 'crin'], transaction=True)` to tests in Django-using modules (`test_django_app`, `test_crin_engine`, `test_docx_extraction`, `test_indirect_engine`, `test_isp_engine`, `test_crin_word_extraction`, `test_crin_material_first_workflow`, `test_database_persistence`, `test_component_scoring`, and the new UI and rule tests). It keeps the existing legacy skip logic. `transaction=True` is needed because `database.py` opens its own connection and must see committed rows.
  - The module-level `django.setup()` calls in the existing tests stay; they are harmless under pytest-django.
- Result: the 7 failures pass, and no test touches `spectral_lab.db` or `crin_lab.db`. A guard test asserts that the mtimes of both production files are unchanged.

**G.2 Confidence guard**

- `services/common/caps.py` provides `assert_no_certainty(payload)`, used in tests.
- `clamp_confidences(payload)` is applied at the end of both services only if the property test finds a violation. A known candidate is the legacy `rules.json`, which has `"confidence": 1.0` per rule. The retired engine should not reach any API, and the test will confirm this.

**G.3 Review findings in other modules (each fixed, or reported with a reason)**

| # | Module | Finding | Disposition |
|---|---|---|---|
| R-1 | `database.py` | Hard-coded production DB path, used by `services/prediction/engine.py` and the tests | Fix (G.1) |
| R-2 | `services/prediction/engine.py` | History id `hist-<ms>` can collide when two analyses finish in the same millisecond | Fix: `hist-<ms>-<6 hex>`. The id stays a string, so the contract is unchanged. |
| R-3 | `rule_engine/component_scoring.py` | Uses the global KB for discriminators | Fix (C.4) |
| R-4 | `training/build_crin_historic_dataset.complaint_id` | Maps `CRI.I.24-16` / `CRI.I.24-70` reports in the CRIN corpus to `CRIN.I.*` ids | Report only. Changing it would regenerate the CRIN artifacts (3.9). The batch workbook flags these 2 complaints. |
| R-5 | `apps/crin/views.py`, `apps/analyzer/views.py`, history views | `except Exception: pass` hides errors (UI-4 is one case) | Fix: log through `logging.getLogger('dhatu_bodh')` |
| R-6 | `services/knowledge/kb.save_family_customization` | Writes `materials.json` in place without a backup | Report and add a timestamped `.bak` before write. The knowledge-editor behaviour stays otherwise unchanged (3.7). |
| R-7 | All APIs | `csrf_exempt` and no authentication | Report only (out of scope). The new rule and batch endpoints enforce CSRF. |
| R-8 | `data_prep/phase1_prepare.py` | Quarantines every spectrum instead of repairing the `In` shift | Reuse `cri_row_cleaner` there behind a `--repair-shift` flag. The default output is unchanged. |
| R-9 | `rule_engine/real_data.py`, `training/derive_knowledge.py`, `training/validate_loco.py` | Depend on `data/EDS Consolidation.xlsx`, which is not on disk | Report. These scripts print a clear "missing input" message instead of a traceback. |
| R-10 | `indirect_engine`, `isp`, `validation`, `backend/ingestion` | Not yet reviewed line by line | Reviewed during implementation. Every finding is added to this table with a test where practical. |

## Testing Strategy

### Validation Approach

The testing strategy follows a two-phase approach. First, surface counterexamples that demonstrate the bug on unfixed code. Then verify the fix works correctly and preserves existing behavior. Snapshots of the unfixed behaviour are captured first:
- the API key-set and type snapshot for the four prediction endpoints, on 10 fixed inputs
- CRI and CRIN predictions on all historic particles with defaults
- CRIN CV metrics

These snapshots go to `tests/data/baseline_snapshots/` before any engine code changes.

### Exploratory Bug Condition Checking

**Goal**: Surface counterexamples that demonstrate the bug BEFORE implementing the fix. Confirm or refute the root cause analysis. If we refute, we will need to re-hypothesize.

**Test Plan**: Write tests and scripts that exercise each bug-condition kind on the UNFIXED code to observe failures and understand the root cause.

**Test Cases**:
1. **CRI grouped baseline**: Run the A.4 harness with only the `rule_engine` engine on the unfixed code (the harness is new; the engine is unchanged). Record per-component hit@1/hit@3 for CRI_INJECTOR_BODY, ARMATURE_PLATE, ARMATURE_GUIDE and VFK_SHIM. Expect values near the LOSO figures, which confirms root cause 2. If overall hit@3 is far below 0.95, raise this with the user (see Open decisions).
2. **Same-steel tie test**: For F1a/F2 particles, show that the fingerprint compatibility gap between the analyst component and the top-ranked component is under 0.05 in most misses (confirms root cause 2). If not, re-hypothesize (e.g. alias or label mapping errors).
3. **Shift detection on real rows**: Run the cleaner's detection on `EDS_Internal_Report_Particle_Dataset(2).csv` and `eds_spectra_clean(1).csv`. Count rows with `In` non-empty, how many pass the shift test, and how many are ambiguous. This confirms that the shift is by one column.
4. **Override has no path**: Construct a modified `KnowledgeBase` with F1a disabled and call `run_prediction` (will fail on unfixed code: there is no way to pass it, and `score_component` still reads the global KB).
5. **Particle render**: Node test calling the current `results.js` render path with a CRIN payload that has `particles` (will fail: nothing rendered).
6. **Workspace leak**: Django client plus a sessionStorage simulation. Store a CRIN result and load `/analyzer/results/`; the CRI page shows CRIN data (will fail on unfixed code). Call the history view with a legacy CRIN row without `full_result_json`; the row is missing (will fail).
7. **Family list gap**: `crin_engine/scoring.predict_crin_spectrum` on an INJECTOR_BODY historic particle labelled Cr-Mn never lists INJECTOR_BODY (will fail).
8. **Mismatch existence**: List `Valve piece` rows of `CRIN_Spectra_Consolidation.csv` with W ≥ 3 wt% and Mo ≥ 3 wt% on a metal basis (expected to be non-empty).
9. **Fresh DB**: `pytest -q` shows the 7 `no such table` failures (already observed: 7 failed, 177 passed, 159 skipped).

**Expected Counterexamples**:
- CRI weak components score low hit@1 under grouped CV, with near-tied fingerprint scores
- `In`-shifted rows produce Mn-dominant or >100% "materials"
- No override reaches the engines; `particles` never rendered; CRIN data on CRI pages
- Possible causes: missing CRI pipeline, composition-only ranking, file-only rules, UI built before the payload, spec-based family lists, unverified labels, production DB path in tests

### Fix Checking

**Goal**: Verify that for all inputs where the bug condition holds, the fixed function produces the expected behavior.

**Pseudocode:**
```
FOR ALL input WHERE isBugCondition(input) DO
  result := F'(input)
  ASSERT expectedBehavior(input, result)
END FOR
```

Concretely:
- `cri_validation.json` exists, with `split = complaint_grouped`, all metrics, and `status`/`missing_inputs` set.
- B.3 comparison table: each weak component's hit@3 is above baseline or marked insufficient.
- Every rejected rule payload returns field errors and leaves the active version unchanged.
- The particle panel renders for every historic CRIN payload.
- `rule_validation_<ws>.json` has a row for every family and family×component pair.
- The workbook has the 7 sheets.
- `pytest` reports no `no such table` errors.

### Preservation Checking

**Goal**: Verify that for all inputs where the bug condition does NOT hold, the fixed function produces the same result as the original function.

**Pseudocode:**
```
FOR ALL input WHERE NOT isBugCondition(input) DO
  ASSERT F(input) = F'(input)      // modulo additive keys ruleSet, predictionEngine, basis, historicParticle
END FOR
```

**Testing Approach**: Property-based testing is recommended for preservation checking because:
- It generates many test cases automatically across the input domain
- It catches edge cases that manual unit tests might miss
- It provides strong guarantees that behavior is unchanged for all non-buggy inputs

**Test Plan**: Observe behavior on UNFIXED code first for default-rule predictions, extraction, history and API contracts. Then write property-based tests that capture that behavior.

**Test Cases**:
1. **CRIN default predictions**: For all 423 historic particles in `crin_spectra.jsonl`, the fixed `predict_crin_particle(params=None)` and `params=defaults()` both equal the snapshot (class, decision, confidence, components).
2. **CRIN CV floor**: `cross_validate(sites, spectra, 5)` meets Property 10 (pytest marker `slow`, run in CI and before `--apply`).
3. **CRI default predictions**: For the historic CRI particles and Hypothesis-generated compositions, the fixed `run_prediction(ruleset=None)` equals the snapshot on `decision`, `familyCode`, `compatibility`, `caveats` and the candidate order. Candidate order is exempt only if B.3 or E.5 corrections were applied.
4. **API contract**: The key/type snapshot is a subset of the fixed responses (Property 11).
5. **Extraction**: `/api/extract` and `/api/crin/extract` output for the files in `data/reports/` equals the snapshot (3.6).
6. **History/feedback/users storage**: Row counts and column sets of the unmanaged tables and `crin_analysis_history` are unchanged after the migrations (3.7).

### Unit Tests

- `tests/test_cri_row_cleaner.py`: each rule in A.2, including the `CRI.Z. 25-09` shifted row, the garbage strings seen in the data, `[pic]`, zero spectra, ambiguous shift and FTIR.
- `tests/test_cri_labels.py`: component and chemistry normalisation, complaint id parsing (`CRI.I. 24-51`, `CRI.Z. 25-09`, `0km_M&M_CRI.I.24.70_113`).
- `tests/test_ruleset_validation.py`: every error code in C.2, unknown keys, type errors, empty enabled set, and per-field paths.
- `tests/test_ruleset_service.py`: save, reset and activate versioning, one active row, routing to the right database (`CRINRuleSet` rows only in `crin`, `CRIRuleSet` only in `default`), virtual version 0 when the table is empty, and cache invalidation.
- `tests/test_engine_overrides.py`: a disabled family is never reported, a band override changes feasibility, the component allowlist and tiers are respected, thresholds change the decision as expected, and knowledge files are byte-identical before and after (sha256).
- `tests/test_historic_metrics.py`: `score()` on small hand-made sets, the insufficient-data rule, and `fold_of` grouping.
- `tests/test_rule_validation.py`: kept/added/pruned/corrected decisions on synthetic support tables, and mismatch flagging (Valve Piece + HSS composition).
- `tests/test_batch_workbook.py`: generate with a 2-fold mini dataset; check sheet names, headers, numeric cell types and the absence of FTIR rows.
- `tests/js/particle_panel.test.mjs` (run with `node --test tests/js`, Node v26 is available): renders the full payload, every field missing or null, wrong types, and escaping.

### Property-Based Tests

Using Hypothesis (Python) and `node:test` with hand-rolled random generators (JS):
- **Property 3**: Random settings documents (valid and mutated). The validator accepts exactly the valid ones, and each mutation gives an error on the mutated path.
- **Property 4**: Random valid rule sets × random compositions drawn around family prototypes. The reported family is enabled, components are in the allowed tiers, `ruleSet.version` matches, and the files are unchanged.
- **Property 5**: Random rows built from clean spectra, then shifted, zeroed or garbage-injected. The outcome is the inverse of the transformation, and repaired sums are 100 ± 2.
- **Property 6**: Random partial payloads. The renderer never throws, and every missing leaf renders as "not available".
- **Property 7**: Random report-id sets and k. No complaint id is in two folds, and train ∩ test = ∅.
- **Property 8**: Random compositions (including empty, single-element, >100 sums and negatives) through both services. No certainty values appear, and abstention holds for non-metallic inputs.
- **Property 12**: Random FTIR markers in names and headers are always excluded.
- **Property 13**: Random compositions. No saved rule set gives the same result as version 0, which gives the same result as the snapshot.

### Integration Tests

- **Page-load smoke** (`tests/test_ui_smoke.py`): Every route in both workspaces is requested with the Django client against the migrated test databases. CRI routes: `/`, `/dashboard/`, `/analyzer/`, `/analyzer/results/`, `/knowledge/`, `/gates/<fid>/` for every family, `/history/`, `/users/`, `/settings/`, `/settings/rules/`, `/reports/`. CRIN routes: `/crin/`, `/crin/dashboard/`, `/crin/analyze/`, `/crin/results/`, `/crin/history/`, `/crin/knowledge/` (each tab), `/crin/reports/`, `/crin/settings/`, `/crin/settings/rules/`. Each request is made both with and without seeded history rows, including a legacy CRIN row without `full_result_json`. The tests assert:
  - status 200 and no template errors
  - every `href` and `src` resolves (internal links fetched once)
  - links on `/crin/...` pages stay under `/crin/` or `/api/crin/`, except shared static and media links
  - every `onclick="fn(...)"` names a function defined in the page's loaded scripts (static check)
- **JS console check**: `node --check` on every file in `static/js`. A Node harness also loads `particle_panel.js` and `results.js` with a minimal DOM stub and the stored payloads, and asserts that no exception is thrown. A short manual Chrome checklist (DevTools console clean on each route) is recorded in `docs/ui_review.md`, because no headless browser is installed.
- **Analyze → results → re-predict** in CRIN: post `/api/crin/analyze` with a historic particle and load `/crin/results/?id=<id>`. The page payload contains `particles`, `ruleSet` and `predictionEngine`. "Re-predict all" goes to `/api/crin/analyze`, and CRI history is unchanged.
- **Rule round trip** per workspace: save an override (disable CRIN-F6, drop MAGNET_HOUSING from CRIN-F4), analyze, check the effect and the recorded version in `crin_analysis_history.full_result_json`, reset, analyze again, and check that the result equals the baseline.
- **Batch**: `python manage.py run_historic_batch --folds 2` on the test fixtures produces the workbook. `GET /api/crin/batch-report/latest` downloads it with the xlsx content type.
- **Full suite**: `pytest -q` passes with 0 failures. The legacy tests are still skipped by default.

### Open decisions to confirm with the user

1. **CRI raw reports**: Only 5 CRI raw reports, plus 2 misfiled in the CRIN corpus, are on disk. CRI validation will be marked partial until the `CRI/0 Km`, `CRI/Field` and `CRI/0 Km/Direct` report folders are supplied.
2. **95% hit@3 target**: The 95% CRI hit@3 figure comes from leave-one-spectrum-out with fixed references. If the complaint-grouped baseline is lower, 2.2's "not below 95%" cannot be met honestly. The design then reports the grouped figures and asks the user to confirm the target.
3. **CRI default engine**: The CRI default engine changes to `combined` only if B.3's data rule passes. Otherwise it stays `rule_engine`, and `combined` remains selectable in rule settings.
