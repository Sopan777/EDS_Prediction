# Implementation Plan

Tasks run in order. Tasks 1 and 2 run on the UNFIXED code. Tasks 3–10 apply the fixes area by area (G.1 infrastructure first, because every later test needs migrated test databases, then A–F, then the remaining G review items). Task 11 re-runs the exploration and preservation tests. Task 12 is the final checkpoint.

Tasks marked **USER INPUT REQUIRED** must stop and ask the user before continuing.

- [x] 1. Write bug condition exploration tests
  - **Property 1: Bug Condition** - Defective inputs get validated, rule-driven, renderable results
  - **CRITICAL**: These tests MUST FAIL on unfixed code. Failure confirms each defect exists
  - **DO NOT attempt to fix the tests or the code when they fail**
  - **NOTE**: The tests encode the expected behavior from `expectedBehavior` in design.md. They validate the fix when they pass after implementation
  - **GOAL**: Surface counterexamples for each `isBugCondition` kind
  - **Scoped PBT Approach**: Most defects are deterministic, so scope each property to the concrete failing cases listed below. Use Hypothesis only where the input domain is open (CRI source rows, rule payloads)
  - If `hypothesis` is not installed in `.venv`, install it into the venv only. Do not edit `requirements.txt` yet (that is task 3.1)
  - Put the tests in `tests/test_bug_exploration.py` and `tests/js/bug_exploration.test.mjs`, one test function per kind:
    - `CRI_VALIDATION` (1.1, 1.4): assert `data/historic/cri_validation.json` exists with `split == "complaint_grouped"`, the metrics `family_acc`, `comp_hit@1`, `comp_hit@3`, `per_component_recall`, and `status`/`missing_inputs` set when raw reports are missing
    - `CRI_PARTICLE` (1.2): assert a grouped-CV report exists with per-component hit@3 for `CRI_INJECTOR_BODY`, `ARMATURE_PLATE`, `ARMATURE_GUIDE`, `VFK_SHIM`, each either above its `baseline` value or marked `"insufficient data (n=…)"`
    - `CRI_SOURCE_ROW` (1.3): the `CRI.Z. 25-09` row `In=2.27, C=1.22, O=1.16, Mn=95.36, Fe=100.0` must come out as `C=2.27, O=1.22, Mn=1.16, Fe=95.36` with outcome `repaired:column_shift`; a `[pic]` text field and a zero spectrum must each get an outcome with a reason (fails today: no cleaner exists)
    - `RULE_EDIT` (1.5–1.7): a rule set with F1a disabled passed to `run_prediction` must never report F1a and must return `ruleSet`/`predictionEngine`; a payload `{"families": {"CRIN-F4": {"element_bands": {"Cr": {"min": 2.2, "max": 0.6}}}}}` must be rejected with field `families.CRIN-F4.element_bands.Cr` and code `min_gt_max`
    - `RESULT_RENDER` (1.8): Node test loads the current `static/js/results.js` render path with a CRIN payload containing `particles[0].candidateComponents[0].notes = "historic analyst reports"` and asserts the notes, `predictionModel` and `ruleEngine` appear in the output
    - `PAGE_LOAD` (1.9): (a) store a CRIN result under the shared key and load `/analyzer/results/`; assert no CRIN data is shown on the CRI page. (b) assert the CRIN results page "Re-Predict All" targets `/api/crin/analyze`, not `/api/analyze`. (c) seed a legacy `crin_analysis_history` row without `full_result_json` and assert it is listed on `/crin/history/`
    - `FAMILY_RULE` (1.10–1.12): `crin_engine/scoring.predict_crin_spectrum` on a historic INJECTOR_BODY particle labelled Cr-Mn must list `INJECTOR_BODY`; `data/historic/rule_validation_crin.json` must have a row for every family and family × component pair
    - `LABELLED_ROW` (1.13): `Valve piece` rows in `CRIN_Spectra_Consolidation.csv` with W ≥ 3 and Mo ≥ 3 wt% (metal basis) must appear in the flagged list (first assert the list of such rows is non-empty)
    - `BATCH_RUN` (1.14): assert `outputs/historic_batch_latest.xlsx` exists with sheets `Summary, Particles, Family_Metrics, Component_Metrics, Rule_Validation, Confusion, Excluded_Flagged` and no FTIR rows
    - `TEST_RUN` (1.15): record the current `pytest -q` result (expected 177 passed, 159 skipped, 7 failed with `no such table: django_session`)
  - Also run the diagnostic scripts from design "Exploratory Bug Condition Checking" items 1–3 and record the output in `docs/exploration_findings.md`:
    - CRI grouped baseline: `rule_engine` hit@1/hit@3 for the 4 weak components under `md5(report_id) % 5` folds
    - Same-steel tie: share of F1a/F2 misses where the fingerprint compatibility gap between the analyst component and the top-ranked component is < 0.05
    - Shift detection: counts of `In`-non-empty rows, rows passing the shift test, and ambiguous rows in `EDS_Internal_Report_Particle_Dataset(2).csv` and `eds_spectra_clean(1).csv`
  - If a root-cause hypothesis is refuted (for example, the tie gap is not small), write the counter-hypothesis in `docs/exploration_findings.md` before moving on
  - Run the tests on UNFIXED code
  - **EXPECTED OUTCOME**: Tests FAIL (this is correct; it proves the defects exist)
  - Document the counterexamples found
  - Mark the task complete when the tests are written, run, and the failures are documented
  - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.12, 1.13, 1.14, 1.15_

- [x] 2. Write preservation property tests (BEFORE implementing fix)
  - **Property 2: Preservation** - Default-path behaviour is unchanged
  - **IMPORTANT**: Follow observation-first methodology. Capture snapshots on the UNFIXED code before any engine code changes
  - Write `tests/tools/capture_baseline.py` and run it to write `tests/data/baseline_snapshots/`:
    - API key-set and JSON-type snapshot for `/api/analyze`, `/api/predict-spectrum`, `/api/crin/analyze`, `/api/crin/predict-spectrum` on 10 fixed inputs
    - CRIN `predict_crin_particle` output (class, decision, confidence, components) for all 423 particles in `crin_spectra.jsonl`
    - CRI `run_prediction` output (`decision`, `familyCode`, `compatibility`, `caveats`, candidate order) for the fixed inputs and the historic CRI particles available on disk
    - CRIN complaint-grouped 5-fold CV metrics
    - `/api/extract` and `/api/crin/extract` output for the files in `data/reports/`
    - Row counts and column sets of the unmanaged tables and `crin_analysis_history`
    - sha256 of `crin_sites.csv`, `crin_spectra.jsonl`, `crin_historic_model.json`, `crin_validation.json` and every shipped knowledge file
  - Write `tests/test_preservation.py` with these properties (Hypothesis where the domain is open):
    - 3.1 / Property 10: CRIN CV with defaults gives family_acc ≥ 0.896, comp_hit@1 ≥ 0.8696 (87.0%), comp_hit@3 ≥ 0.9231 (92.3%), comp_first@1 ≥ 0.8395 (84.0%); mark `slow`
    - 3.2 / Property 11: each response key set (recursively, for snapshot keys) is a superset of the snapshot with the same JSON types; `predictionModel` stays a string
    - 3.3 / Property 8: for random compositions (empty, single-element, sums > 100, negatives) no `confidence`, `compatibility`, `probability` or `share` is ≥ 1.0 and no `*Pct` is ≥ 100; non-metallic inputs abstain
    - 3.4 / Property 12: random FTIR markers in file names and headers are always excluded
    - 3.5 / Property 13: default predictions equal the snapshot for random compositions and all historic particles
    - 3.6: extraction output equals the snapshot
    - 3.7: unmanaged-table and `crin_analysis_history` row counts and column sets equal the snapshot
    - 3.8: the 177 passing tests keep passing (record the passing node ids in the snapshot folder)
    - 3.9: the four CRIN baseline artifacts are byte-identical to the snapshot hashes
  - Run the tests on UNFIXED code. Tests that need Django DB access may be marked `xfail(strict=False)` with reason `no such table` until task 3 lands; all others must pass
  - **EXPECTED OUTCOME**: Tests PASS (this confirms the baseline behavior to preserve)
  - Mark the task complete when the tests are written, run, and passing on unfixed code
  - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9_

- [x] 3. Fix test infrastructure (design area G.1)

  - [x] 3.1 Add pytest-django and test database settings
    - Add `pytest-django>=4.8` and `hypothesis>=6.100` to `requirements.txt` under Testing
    - Create `pytest.ini` with `DJANGO_SETTINGS_MODULE = config.settings`, `testpaths = tests`, and the `legacy` and `slow` markers
    - In `config/settings.py` add file-based `TEST.NAME` entries `.pytest_dbs/test_spectral_lab.db` and `.pytest_dbs/test_crin_lab.db`; add `.pytest_dbs/` to `.gitignore`
    - _Bug_Condition: isBugCondition(TEST_RUN) where checkout = fresh AND testUsesDjangoDB(test)_
    - _Expected_Behavior: expectedBehavior(TEST_RUN): no 'no such table' failure_
    - _Preservation: 3.8 currently passing tests keep passing; 159 legacy tests stay skipped_
    - _Requirements: 1.15, 2.15, 3.8_

  - [x] 3.2 Remove the hard-coded production DB path (R-1)
    - Add `_db_path()` to `database.py`: return `settings.DATABASES['default']['NAME']` when Django settings are configured, otherwise `REPO_ROOT/"spectral_lab.db"`; resolve it per call
    - _Bug_Condition: isBugCondition(TEST_RUN)_
    - _Expected_Behavior: tests never write to `spectral_lab.db` or `crin_lab.db`_
    - _Preservation: 3.7 production storage unchanged_
    - _Requirements: 1.16, 2.15, 2.16, 3.7_

  - [x] 3.3 Migrate and seed test databases in `tests/conftest.py`
    - Override `django_db_setup`: run the default setup (creates and migrates `default` and `crin`), then run `database.init_db()` against the test default DB to create and seed the unmanaged tables
    - In `pytest_collection_modifyitems`, add `django_db(databases=['default', 'crin'], transaction=True)` to the Django-using modules listed in design G.1; keep the existing legacy skip logic
    - Add `tests/test_production_db_guard.py`: the mtimes of `spectral_lab.db` and `crin_lab.db` are unchanged by the test session
    - Remove any `xfail` added in task 2 for `no such table`
    - _Bug_Condition: isBugCondition(TEST_RUN)_
    - _Expected_Behavior: the 7 failures pass_
    - _Preservation: 3.8_
    - _Requirements: 2.15, 3.8_

  - [x] 3.4 Verify the TEST_RUN exploration case now passes
    - **Property 1: Expected Behavior** - TEST_RUN subset
    - Re-run the `TEST_RUN` test from task 1 and `pytest -q`; confirm 0 `no such table` failures
    - _Requirements: 2.15_

- [x] 4. Fix the CRI historic dataset and evaluation (design area A)

  - [x] 4.1 Place the tabular CRI labels in the repo data folder
    - Copy `C:\Users\A\Downloads\EDS_Internal_Report_Particle_Dataset(2).csv` to `data/primary/EDS_Internal_Report_Particle_Dataset.csv`; do not hard-code the Downloads path in any script
    - Keep `eds_spectra_clean(1).csv` available as an optional `--table` input (copy to `data/primary/eds_spectra_clean.csv`)
    - _Bug_Condition: isBugCondition(CRI_VALIDATION)_
    - _Expected_Behavior: tabular inputs discoverable by the builder_
    - _Preservation: 3.9 CRIN artifacts untouched_
    - _Requirements: 2.1, 2.4_

  - [x] 4.2 Implement `training/cri_row_cleaner.py`
    - Pure functions returning `(clean_row, outcome, reasons[])` for every rule in design A.2: FTIR, binary garbage (15% non-printable, control chars, `[pic]`, ≥ 6-char garbage run), aligned spectrum, column shift by one (`In` non-empty, last value 100 ± 0.6, rest sums to 100 ± 2.0), ambiguous shift, zero spectrum, out-of-range value, no spectra left, duplicate particle
    - Write `tests/test_cri_row_cleaner.py` with the `CRI.Z. 25-09` row, real garbage strings, `[pic]`, zero spectra, ambiguous shift and FTIR
    - Write a Hypothesis test for Property 5: clean spectra that are shifted, zeroed or garbage-injected get the inverse outcome; repaired sums are 100 ± 2 and `In` is empty
    - _Bug_Condition: isBugCondition(CRI_SOURCE_ROW): hasBinaryGarbage OR columnShifted OR isZeroSpectrum_
    - _Expected_Behavior: outcome IN {kept, repaired:*, excluded:*} AND reason != ''_
    - _Preservation: 3.4 FTIR excluded_
    - _Requirements: 1.3, 2.3, 3.4_

  - [x] 4.3 Implement `rule_engine/historic_labels.py`
    - `parse_cri_component_sources`, `normalize_cri_chemistry`, `cri_complaint_id` as in design A.3; NHB/Body recorded as `uncertain`; unknown tokens kept in `components_unresolved`
    - Write `tests/test_cri_labels.py` covering `CRI.I. 24-51`, `CRI.Z. 25-09`, `0km_M&M_CRI.I.24.70_113`
    - _Bug_Condition: isBugCondition(CRI_VALIDATION)_
    - _Expected_Behavior: labels mapped to CRI fingerprint ids and family ids without invented labels_
    - _Preservation: no change to CRIN `crin_engine/historic_labels.py`_
    - _Requirements: 2.1, 2.4_

  - [x] 4.4 Share the metric and fold code
    - Move `score()` unchanged into `training/historic_metrics.py`; re-export it from `training/evaluate_crin_historic.py` so CRIN imports stay valid; reuse `fold_of(report_id, k) = md5(report_id) % k`
    - Add the `MIN_EVAL_SUPPORT = 5` "insufficient data (n=…)" rule
    - Write `tests/test_historic_metrics.py` and a Hypothesis test for Property 7: no complaint id is in two folds and train ∩ test = ∅
    - _Bug_Condition: isBugCondition(CRI_VALIDATION)_
    - _Expected_Behavior: split = complaint_grouped_
    - _Preservation: 3.1 CRIN CV numbers unchanged (fold assignment identical)_
    - _Requirements: 2.1, 2.2, 3.1_

  - [x] 4.5 Implement `training/cri_report_parser.py` and `training/build_cri_historic_dataset.py`
    - Input discovery in the order of design A.1: raw reports (`data/cri_reports_raw/CRI/**`, `data/reports/*CRI.I*`, `--raw <dir>`; `.doc` via `training/convert_doc_to_docx.ps1`; `.pdf` via `services/eds/extractor.py`; the 2 CRI reports in the CRIN corpus read in place from `data/crin_reports_docx`), then tabular fallback (`data/primary/…`, `--table`)
    - Raw report wins over a tabular row for the same complaint
    - Write `data/historic/cri_sites.csv`, `cri_spectra.jsonl`, `cri_build_log.json` with `source_kind`, `clean_outcome`, outcome counts per code, `missing_inputs.raw_reports` and `"status": "partial"` plus the message asking for the CRI report folder when any are missing
    - _Bug_Condition: isBugCondition(CRI_VALIDATION) AND missing raw reports (1.4)_
    - _Expected_Behavior: partial status with missing inputs listed; no invented labels_
    - _Preservation: 3.4 FTIR excluded; 3.9 CRIN artifacts not regenerated_
    - _Requirements: 1.3, 1.4, 2.3, 2.4, 3.4, 3.9_

  - [x] 4.6 Implement `training/evaluate_cri_historic.py`
    - Evaluate engine `rule_engine` (unfixed engine, recorded as the `baseline` block) under complaint-grouped 5-fold CV
    - Leakage check: hash knowledge-file reference spectra against evaluation spectra; report overlaps in `leakage_check` and exclude them from test folds
    - Score the 5 on-disk CRI raw reports (complaints 26-96, 26-108, 26-130, 26-146, 26-189) as a separate raw-report hold-out block; they are never in a training fold
    - Write `data/historic/cri_validation.json` with `status`, `missing_inputs`, `clean_counts`, `baseline`, `holdout_raw_reports`, per-family, per-component and confusion
    - _Bug_Condition: isBugCondition(CRI_VALIDATION)_
    - _Expected_Behavior: report HAS family_acc, comp_hit@1, comp_hit@3, per_component_recall; status partial with missing_inputs when raw reports are missing_
    - _Preservation: engine code unchanged in this step_
    - _Requirements: 1.1, 1.4, 2.1, 2.4_

  - [x] 4.7 **USER INPUT REQUIRED**: Request the raw CRI report folders
    - Ask the user for the `CRI/0 Km`, `CRI/Field` and `CRI/0 Km/Direct` report folders, listing the complaints in `missing_inputs.raw_reports`
    - If supplied, re-run tasks 4.5 and 4.6 with `--raw <dir>` and confirm `status` changes to `complete` (or fewer missing inputs)
    - If not supplied, keep `status: partial` and continue; do not invent labels
    - _Requirements: 2.4_

  - [x] 4.8 Verify the CRI_VALIDATION and CRI_SOURCE_ROW exploration cases now pass
    - **Property 1: Expected Behavior** - CRI_VALIDATION and CRI_SOURCE_ROW subsets
    - Re-run the same tests from task 1; do not write new ones
    - _Requirements: 2.1, 2.3, 2.4_

- [x] 5. Improve weak CRI components with a CRI particle model (design area B)

  - [x] 5.1 Implement `rule_engine/historic_particle.py`
    - Import `spectrum_features`, `_quantile`, `_robust`, `_class_score` from `crin_engine/particle.py`; do not modify that file
    - One class per CRI family id; rule-band prototypes from `materials.json` for classes with < 15 particles
    - Rank-weighted component priors per class and per `(class, location)` with the CRI location table (Z hole, NB seat, IC stud, armature/AH plate, VFK spring, magnet group, valve piece, bar filter, O-ring, other); blend with `w = lt/(lt+5)` when pseudo-counts < 5
    - Cap confidences at 0.95
    - _Bug_Condition: isBugCondition(CRI_PARTICLE) for CRI_INJECTOR_BODY, ARMATURE_PLATE, ARMATURE_GUIDE, VFK_SHIM_
    - _Expected_Behavior: hit3_fixed(c) > hit3_baseline(c) or 'insufficient data'_
    - _Preservation: 3.3 no confidence ≥ 1.0; CRIN particle model unchanged_
    - _Requirements: 1.2, 2.2, 3.3_

  - [x] 5.2 Implement `training/build_cri_historic_model.py`
    - Fit on all CRI particles and write `rule_engine/knowledge/cri_historic_model.json`; `cross_validate()` uses the folds from task 4.4
    - _Bug_Condition: isBugCondition(CRI_PARTICLE)_
    - _Expected_Behavior: model artifact fitted only from labelled, cleaned rows_
    - _Preservation: 3.4, 3.9_
    - _Requirements: 2.2_

  - [x] 5.3 Add the `combined` CRI engine in `services/prediction/engine.py`
    - Family decision stays the rule engine's; candidates pass the fingerprint gate (`compatibility ≥ 0.15`); score = `α·historic_share + (1−α)·fingerprint_compatibility`, α from `component_prior_weight`, fitted in CV from {0.0, 0.25, 0.5, 0.75}
    - Add `basis`, `historicSupport`, `share` per candidate and a top-level `historicParticle` block; `confidence` keeps its current meaning
    - Components with no historic support keep the fingerprint score and get `basis: "fingerprint only (no historic cases)"`
    - _Bug_Condition: isBugCondition(CRI_PARTICLE)_
    - _Expected_Behavior: weak-component hit@3 above baseline_
    - _Preservation: 3.2 additive keys only; 3.5 default engine unchanged until B.3 accepts_
    - _Requirements: 2.2, 3.2, 3.5_

  - [x] 5.4 Run the B.3 engine comparison
    - Add `--compare` to `training/evaluate_cri_historic.py`: run `rule_engine`, `historic_model`, `combined` on the same folds and the raw-report hold-out; write the table into `cri_validation.json` and `docs/cri_engine_comparison.md`
    - Apply the B.3 acceptance rule: `combined` becomes the CRI default only if each weak component's hit@3 is above baseline (or insufficient data) AND overall hit@3 ≥ 0.95 and not below the grouped baseline
    - _Bug_Condition: isBugCondition(CRI_PARTICLE)_
    - _Expected_Behavior: expectedBehavior(CRI_PARTICLE)_
    - _Preservation: 3.5 default stays `rule_engine` if the rule fails_
    - _Requirements: 2.2, 3.5_

  - [x] 5.5 **USER INPUT REQUIRED**: Confirm the hit@3 target and the CRI default engine
    - Show the user the grouped `rule_engine` baseline, the `combined` figures and the hold-out figures
    - If the grouped baseline overall hit@3 is below 0.95, explain that the 95% figure came from leave-one-spectrum-out and ask the user to confirm the target to use for 2.2
    - Ask the user to confirm switching the CRI default engine to `combined` when the B.3 rule passes
    - Record the decision in `docs/cri_engine_comparison.md`
    - _Requirements: 2.2, 3.5_

  - [x] 5.6 Verify the CRI_PARTICLE exploration case now passes
    - **Property 1: Expected Behavior** - CRI_PARTICLE subset
    - Re-run the same test from task 1 against the confirmed target
    - _Requirements: 2.2_

- [x] 6. Add rule customization (design area C)

  - [x] 6.1 Implement the settings schema and validator in `apps/rules/schema.py`
    - `RULESET_SCHEMA` and `validate_overrides(workspace, payload)` returning `[{field, code, message}]` for every rule in design C.2: `invalid_choice`, `unknown_family`, `unknown_element`, `out_of_range`, `min_gt_max`, `unknown_component`, `duplicate_component`, `probability_out_of_range`, `threshold_order`, `empty_rule_set`, `knowledge_invalid`, `unknown_field`, `invalid_type`
    - Type checks run before range checks
    - Write `tests/test_ruleset_validation.py` and a Hypothesis test for Property 3: the validator accepts exactly the valid documents; each mutation gives an error at the mutated path
    - _Bug_Condition: isBugCondition(RULE_EDIT)_
    - _Expected_Behavior: invalid payload → 400 with field errors, active rule set unchanged_
    - _Preservation: 3.5 no effect when nothing is saved_
    - _Requirements: 1.6, 2.6_

  - [x] 6.2 Add the `CRIRuleSet` and `CRINRuleSet` models and migrations
    - Back up `spectral_lab.db` and `crin_lab.db` with a timestamped copy before running any migration
    - `AbstractPredictionRuleSet` in `apps/rules/models.py`; `CRIRuleSet` (app `rules`, table `cri_rule_sets`, `migrations/0001_initial.py`, routed to `default`); `CRINRuleSet` in `apps/crin/models.py` (table `crin_rule_sets`, `apps/crin/migrations/0002_crinrulesets.py`, routed to `crin`)
    - Partial unique constraint for one active row per table; register `apps.rules` in `INSTALLED_APPS`; check `config/db_router.py` routes `rules` to `default`
    - Migrations only create new tables; history tables get no new columns
    - _Bug_Condition: isBugCondition(RULE_EDIT): no persistence (1.7)_
    - _Expected_Behavior: settings persist per workspace across restarts_
    - _Preservation: 3.7 existing stored data unchanged_
    - _Requirements: 1.7, 2.7, 3.7_

  - [x] 6.3 Implement `services/rules/ruleset.py`
    - `get_active_ruleset(workspace)` with virtual version 0 when the table is empty or missing; frozen `EffectiveRules`; LRU cache per `(workspace, checksum)` cleared on save, reset and activate
    - `build_cri_kb`, `build_crin_families`, `cri_scoring_params`, `crin_particle_params`, `save_ruleset` (versions `max + 1` in `transaction.atomic(using=db)`), `reset_ruleset` (new version, `is_reset=True`), `activate`, `defaults_checksum`
    - Never write to knowledge files
    - Write `tests/test_ruleset_service.py`: versioning, one active row, CRINRuleSet rows only in `crin`, CRIRuleSet rows only in `default`, version 0 fallback, cache invalidation
    - _Bug_Condition: isBugCondition(RULE_EDIT)_
    - _Expected_Behavior: activeRuleSet().version = prev.version + 1 after a valid save_
    - _Preservation: 3.5 version 0 equals shipped defaults_
    - _Requirements: 2.5, 2.7, 3.5_

  - [x] 6.4 Add `ScoringParams` and KB injection to the CRI rule engine (includes R-3)
    - `rule_engine/scoring.py`: frozen `ScoringParams` with defaults equal to the current constants; optional `params` on `score_family`, `predict_spectrum`, `predict_particle`; `MAX_COMPATIBILITY` stays 0.95 and is not overridable
    - `rule_engine/component_scoring.py`: `score_component(..., kb=None)`, `rank_components(..., kb=None, allowed_ids=None)` with supported tier before low-prior tier
    - _Bug_Condition: isBugCondition(RULE_EDIT)_
    - _Expected_Behavior: thresholds and component lists follow the rule set_
    - _Preservation: 3.3, 3.5 default params give identical results_
    - _Requirements: 1.5, 2.5, 2.16, 3.3, 3.5_

  - [x] 6.5 Add `CrinParticleParams` and family injection to the CRIN engines
    - `crin_engine/particle.py`: `predict_crin_particle(spectra, location_hint=None, model=None, params=None)`; `params=None` keeps today's code path exactly
    - `crin_engine/scoring.py` / `material_families.py`: `predict_crin_spectrum(..., families=None, params=None)`; filter components to the family's tiered list
    - _Bug_Condition: isBugCondition(RULE_EDIT)_
    - _Expected_Behavior: enabled classes, location prior weight, thresholds and component tiers follow the rule set_
    - _Preservation: 3.1 CRIN CV floor; 3.5_
    - _Requirements: 2.5, 3.1, 3.5_

  - [x] 6.6 Wire rule sets into both prediction services and record them in results
    - `run_prediction(..., ruleset=None)`, `predict_single_spectrum_full(..., ruleset=None)`, `run_crin_prediction(..., ruleset=None)` resolve the active rule set and implement the C.6 engine table
    - Add `ruleSet {workspace, id, version, checksum, defaultsChecksum, isDefault}` and `predictionEngine {id, label}` to every payload; stored inside `full_result_json`; `predictionModel` keeps its current string values
    - Add `rule_set_version` and `engine` to the CRI `log_event` and the CRIN audit details
    - _Bug_Condition: isBugCondition(RULE_EDIT) (1.7)_
    - _Expected_Behavior: nextPrediction().ruleSet.version = activeRuleSet().version_
    - _Preservation: 3.2 additive keys only; 3.7 no new history columns_
    - _Requirements: 2.5, 2.7, 3.2, 3.7_

  - [x] 6.7 Add the rule settings API
    - `apps/rules/views.py`: one view class parameterised by workspace; routes from design C.7 in `config/urls.py` and `apps/crin/api_urls.py`
    - CSRF enforced; body limited to 256 KB; malformed JSON returns 400; save/reset return 201
    - _Bug_Condition: isBugCondition(RULE_EDIT)_
    - _Expected_Behavior: validate/save/reset/versions/activate behave per C.7_
    - _Preservation: 3.2 existing endpoints unchanged_
    - _Requirements: 2.5, 2.6, 2.7, 3.2_

  - [x] 6.8 Add the rule settings UI pages
    - `/settings/rules/` and `/crin/settings/rules/` using `templates/rules/settings.html` and `static/js/rules_settings.js`; link from `/settings/` and `templates/crin/settings.html`
    - Sections: engine radio, family table (enable toggle, tier editor with reorder, band min/max), prior sliders, abstention thresholds, Validate / Save as new version / Reset to defaults, version history with Activate, effective-vs-default diff
    - Show API errors next to the input whose `data-field` equals the error `field`; use `window.RULES_API_URL` so the page never posts across workspaces
    - _Bug_Condition: isBugCondition(RULE_EDIT) (1.5)_
    - _Expected_Behavior: user can set every option listed in 2.5_
    - _Preservation: 3.7 users page unchanged apart from the new link_
    - _Requirements: 1.5, 2.5, 2.6_

  - [x] 6.9 Write the override and round-trip tests
    - `tests/test_engine_overrides.py` plus a Hypothesis test for Property 4: disabled family never reported, band override changes feasibility, components stay in the allowed tiers, thresholds move the decision, `ruleSet.version` matches, knowledge files byte-identical (sha256)
    - Integration round trip per workspace: disable CRIN-F6 and drop MAGNET_HOUSING from CRIN-F4, analyze, check the effect and the version in `crin_analysis_history.full_result_json`, reset, analyze again and compare with the baseline
    - _Requirements: 2.5, 2.6, 2.7_

  - [x] 6.10 Verify the RULE_EDIT exploration case now passes
    - **Property 1: Expected Behavior** - RULE_EDIT subset
    - Re-run the same test from task 1
    - _Requirements: 2.5, 2.6, 2.7_

- [x] 7. Fix the UI (design area D)

  - [x] 7.1 Implement `static/js/particle_panel.js`
    - Pure `renderParticlePanelHtml(payload)` and `notAvailable(v)`, exported via `module.exports` under Node
    - Render per particle: `siteName`, `spectrumIndices`, `decision` badge with `reason`, `materialFamily`, `familyCode`, `gradeHint`, `confidencePct`, `isExternal`, `alternatives`, ranked `candidateComponents` (`name`, `compatibilityPct`, `notes`, `basis`), `historicParticles`, `medianMetalBasis`; report level: `predictionModel`, `predictionEngine.label`, `ruleSet.version`, collapsible `ruleEngine`
    - "not available" for `undefined`, `null`, `""`, `[]`, `{}`, `NaN`; everything through `escapeHtml`; non-array `candidateComponents` treated as `[]`
    - Write `tests/js/particle_panel.test.mjs` (`node --test tests/js`) with a random-payload generator for Property 6: never throws; every missing leaf renders "not available"; escaping works
    - _Bug_Condition: isBugCondition(RESULT_RENDER)_
    - _Expected_Behavior: expectedBehavior(RESULT_RENDER): noJsException AND every field shown or 'not available'_
    - _Preservation: 3.2 payload fields unchanged_
    - _Requirements: 1.8, 2.8_

  - [x] 7.2 Wire the particle panel into the results and history pages
    - Load `particle_panel.js` before `results.js` in `templates/crin/results.html`, `templates/crin/history.html` and the CRI templates (for `historicParticle`); add `#particle-panel`
    - `renderAllResultsPage()` calls `renderParticlePanel()` inside `try/catch` that logs and shows "Particle analysis not available"
    - `services/crin/engine.py`: add `"basis"` in `_particle_component_candidates`; include `ruleEngine` when particles exist but the historic model abstained
    - _Bug_Condition: isBugCondition(RESULT_RENDER)_
    - _Expected_Behavior: particle panel shown for every CRIN payload_
    - _Preservation: 3.2 additive keys only_
    - _Requirements: 1.8, 2.8, 3.2_

  - [x] 7.3 Use separate sessionStorage keys per workspace (UI-1)
    - `results.js` reads and writes `window.STORAGE_PREDICTION_KEY || 'DHATU_LATEST_PREDICTION'`; `templates/crin/results.html` sets `STORAGE_PREDICTION_KEY = "dhatu_bodh_crin_prediction_result"`; `analyzer.js` mirrors to the common key only when `STORAGE_PREDICTION_KEY` is unset
    - _Bug_Condition: isBugCondition(PAGE_LOAD): CRIN result shown on CRI results page_
    - _Expected_Behavior: each workspace shows only its own latest result_
    - _Preservation: 3.2 CRI flow keeps the existing key_
    - _Requirements: 1.9, 2.9_

  - [x] 7.4 Send CRIN "Re-Predict All" to the CRIN endpoint (UI-2)
    - `repredictAllSpectra` uses `window.ANALYZE_API_URL || '/api/analyze'`; `templates/crin/results.html` sets `ANALYZE_API_URL = "{% url 'crin_api:api_crin_analyze' %}"`; add `case_info.particle_location` from `reportPredictionState.location`
    - _Bug_Condition: isBugCondition(PAGE_LOAD): re-predict runs CRI engine and writes CRI history_
    - _Expected_Behavior: re-predict hits `/api/crin/analyze`; CRI history unchanged_
    - _Preservation: 3.2, 3.7_
    - _Requirements: 1.9, 2.9_

  - [x] 7.5 Fix legacy CRIN history reconstruction (UI-4, R-5)
    - `_reconstruct_full_result_from_crin_history` calls `predict_single_crin_spectrum_full(spec=comp, spec_index=1, meta={...}, location_hint=rec.particle_location or '')`
    - Replace `except Exception: pass` in `crin_history_view` (and the other cases listed under R-5 in `apps/crin/views.py`, `apps/analyzer/views.py`, history views) with `logging.getLogger('dhatu_bodh').warning(...)` plus a placeholder payload so the record still lists
    - _Bug_Condition: isBugCondition(PAGE_LOAD): legacy rows vanish from history_
    - _Expected_Behavior: every legacy row is listed_
    - _Preservation: 3.7 stored history rows unchanged_
    - _Requirements: 1.9, 1.16, 2.9, 2.16, 3.7_

  - [x] 7.6 Fix the remaining listed UI defects (UI-5 to UI-8)
    - UI-5: `main.js` and `base.html` `triggerGlobalSearch` use `window.WORKSPACE_HOME_URL`, `WORKSPACE_ANALYZER_URL`, `WORKSPACE_KNOWLEDGE_URL` set from `current_module`
    - UI-6: compute `families_count` and `total_reference_spectra` in `crin_dashboard_view`
    - UI-7: grep templates for both `gates/<fid>/` names; keep one path, keep the second name only if used
    - UI-8: grep `knowledge.js` for `customize_component_api`; route it if called, otherwise record it as dead code
    - _Bug_Condition: isBugCondition(PAGE_LOAD)_
    - _Expected_Behavior: links stay in the workspace; controls work_
    - _Preservation: 3.7_
    - _Requirements: 1.9, 2.9_

  - [x] 7.7 Add page-load smoke tests and the UI review log
    - `tests/test_ui_smoke.py`: every CRI and CRIN route from design "Integration Tests", with and without seeded history (including a legacy CRIN row); assert status 200, no template errors, internal `href`/`src` resolve, `/crin/` pages link only under `/crin/` or `/api/crin/` (static/media excepted), every `onclick` function is defined in a loaded script
    - Node harness: `node --check` on every `static/js` file; load `particle_panel.js` and `results.js` with a DOM stub and stored payloads; assert no exception
    - Append each defect found (route, symptom, cause, fix) to `docs/ui_review.md`, plus a manual Chrome DevTools console checklist for each route
    - _Bug_Condition: isBugCondition(PAGE_LOAD)_
    - _Expected_Behavior: http200 AND noConsoleError AND allLinksResolve AND linksStayInWorkspace_
    - _Preservation: 3.7_
    - _Requirements: 1.9, 2.9_

  - [x] 7.8 Verify the RESULT_RENDER and PAGE_LOAD exploration cases now pass
    - **Property 1: Expected Behavior** - RESULT_RENDER and PAGE_LOAD subsets
    - Re-run the same tests from task 1
    - _Requirements: 2.8, 2.9_

- [x] 8. Validate family and component rules (design area E)

  - [x] 8.1 Implement per-family validation in `training/validate_rules.py`
    - `--workspace cri|crin|both`; read historic sites/spectra and knowledge files only
    - Per-family rows: `support`, `precision`, `recall`, `hit_rate`, `band_agreement[el]` with q05/q50/q95, `suggested_band[el]` when agreement < 0.8 and support ≥ `MIN_SUPPORT`, `action`, `evidence` (counts plus up to 5 complaint ids)
    - Write `data/historic/rule_validation_<ws>.json` and `docs/rule_validation_<ws>.md`
    - _Bug_Condition: isBugCondition(FAMILY_RULE): NOT exists(ruleValidation(family))_
    - _Expected_Behavior: ruleValidationRow(family) HAS support, precision, recall, hit_rate, action, evidence_
    - _Preservation: 3.9 baseline artifacts read only_
    - _Requirements: 1.12, 2.12, 3.9_

  - [x] 8.2 Add per-component rows and decisions
    - `support` (rank-weighted), `co_listing_share`, `first_listed_share`, `historic_rank`, `current_rank`, `analyst_confirmed_spec`
    - Constants `MIN_SUPPORT = 3`, `MIN_SHARE = 0.05`, `MISMATCH_P = 0.80`; actions kept / added / pruned → low-prior tier / corrected (order); never delete a component
    - _Bug_Condition: isBugCondition(FAMILY_RULE): unsupported listed components or supported missing components (1.10, 1.11)_
    - _Expected_Behavior: Property 9 support-ordered tiers_
    - _Preservation: 3.5 shipped files unchanged at this step_
    - _Requirements: 1.10, 1.11, 1.12, 2.10, 2.11, 2.12_

  - [x] 8.3 Flag label/chemistry mismatches
    - Flag rows whose analyst first component's expected class differs from the measured class (particle-model probability ≥ `MISMATCH_P`, or a contradicting analyst chemistry cell)
    - Read `CRIN_Spectra_Consolidation.csv` with `--extra-labels <file>` for flagging only; do not merge it into the CRIN training set
    - Exclude flagged rows from E.2/E.3 counts; list them in the report
    - _Bug_Condition: isBugCondition(LABELLED_ROW)_
    - _Expected_Behavior: row IN flaggedRows AND row NOT IN pruningEvidence_
    - _Preservation: 3.9 CRIN training data unchanged_
    - _Requirements: 1.13, 2.13, 3.9_

  - [x] 8.4 Write the correction proposals
    - `--write-proposal` writes `crin_engine/knowledge/family_corrections.proposed.json` and `rule_engine/knowledge/family_corrections.proposed.json` (supported tier order, `low_prior_components`, `component_priors`, optional band corrections); expected to add INJECTOR_BODY to CRIN-F4 and, if supported, CRIN-F5
    - _Bug_Condition: isBugCondition(FAMILY_RULE)_
    - _Expected_Behavior: proposal follows support data_
    - _Preservation: shipped files not yet changed_
    - _Requirements: 2.10, 2.11, 2.12_

  - [x] 8.5 **USER INPUT REQUIRED**: Review the correction proposals before applying
    - Show the user the proposed adds, prunes, reorders and band changes per family with evidence and the flagged-row list
    - Apply only the corrections the user approves
    - _Requirements: 2.10, 2.11, 2.13_

  - [x] 8.6 Implement `--apply` with the CRIN CV guard
    - Merge the approved proposal into the knowledge files; extend `rule_engine/validator.py` and the CRIN loader to accept `low_prior_components` and `component_priors`
    - Run CRIN complaint-grouped 5-fold CV after the merge; refuse to write unless family_acc ≥ 0.896 (89.6%), comp_hit@1 ≥ 0.8696 (87.0%), comp_hit@3 ≥ 0.9231 (92.3%), comp_first@1 ≥ 0.8395 (84.0%), and the CRI grouped CV is not below its pre-merge value
    - Keep a timestamped `.bak` of each knowledge file before writing
    - _Bug_Condition: isBugCondition(FAMILY_RULE)_
    - _Expected_Behavior: Property 9 holds after accepted corrections_
    - _Preservation: 3.1 / Property 10 CRIN CV floor; 3.5 only accepted corrections change defaults_
    - _Requirements: 2.10, 2.11, 3.1, 3.5_

  - [x] 8.7 Use the tiers in ranking (E.6)
    - `crin_engine/particle._rank_components` no-prior fallback and `crin_engine/scoring` rank the supported tier first, then the low-prior tier with `basis: "low prior (no historic support)"`; CRI `rank_components(allowed_ids=...)` does the same
    - _Bug_Condition: isBugCondition(FAMILY_RULE) (1.10)_
    - _Expected_Behavior: unsupported components shown last and marked_
    - _Preservation: 3.1 particle model with priors unchanged_
    - _Requirements: 2.10, 3.1_

  - [x] 8.8 Write the rule validation tests
    - `tests/test_rule_validation.py`: kept/added/pruned/corrected on synthetic support tables; Valve Piece + HSS composition is flagged; a Hypothesis test for Property 9
    - _Requirements: 2.10, 2.11, 2.12, 2.13_

  - [x] 8.9 Verify the FAMILY_RULE and LABELLED_ROW exploration cases now pass
    - **Property 1: Expected Behavior** - FAMILY_RULE and LABELLED_ROW subsets
    - Re-run the same tests from task 1
    - _Requirements: 2.10, 2.11, 2.12, 2.13_

- [ ] 9. Add the batch historic test and Excel export (design area F)

  - [x] 9.1 Implement `training/run_historic_batch.py`
    - `--workspace both --folds 5 --ruleset <file> --out outputs/`; CRIN via `cross_validate` from `build_crin_historic_model.py`, CRI via the task 4.6 harness; every particle predicted by a model that has not seen its complaint
    - Re-check FTIR exclusion on inputs (Property 12)
    - Write `outputs/historic_batch_<YYYYmmdd_HHMM>.xlsx` and copy to `outputs/historic_batch_latest.xlsx`
    - _Bug_Condition: isBugCondition(BATCH_RUN)_
    - _Expected_Behavior: workbook with the 7 sheets and no FTIR rows_
    - _Preservation: 3.4, 3.9_
    - _Requirements: 1.14, 2.14, 3.4, 3.9_

  - [x] 9.2 Build the workbook sheets with openpyxl
    - `Summary`, `Particles`, `Family_Metrics`, `Component_Metrics`, `Rule_Validation`, `Confusion` (long form plus matrix block), `Excluded_Flagged`, with the columns in design F.2
    - `workspace` column on every sheet; frozen, auto-filtered header row; numbers stored as numbers; CRI `Summary` shows `partial` and missing inputs when applicable; R-4 complaints (CRI.I.24-16, CRI.I.24-70 in the CRIN corpus) flagged
    - _Bug_Condition: isBugCondition(BATCH_RUN)_
    - _Expected_Behavior: workbook.sheets = [Summary, Particles, Family_Metrics, Component_Metrics, Rule_Validation, Confusion, Excluded_Flagged]_
    - _Preservation: 3.4_
    - _Requirements: 2.14_

  - [x] 9.3 Add the management command and download endpoints
    - `apps/analyzer/management/commands/run_historic_batch.py`
    - `GET /api/batch-report/latest` and `GET /api/crin/batch-report/latest` return the workbook as `FileResponse` (404 with instructions if none); `POST /api/batch-report/run` with CSRF, file lock `outputs/.batch.lock`, 409 when locked; if a run takes > 60 s, the button shows the management command instead
    - Add "Download historic batch workbook" to `templates/reports/index.html` and `templates/crin/reports.html`
    - _Bug_Condition: isBugCondition(BATCH_RUN)_
    - _Expected_Behavior: workbook downloadable from both workspaces_
    - _Preservation: 3.2, 3.7_
    - _Requirements: 2.14_

  - [x] 9.4 Write the batch tests
    - `tests/test_batch_workbook.py`: 2-fold mini dataset; sheet names, headers, numeric cell types, no FTIR rows; `GET /api/crin/batch-report/latest` returns the xlsx content type
    - _Requirements: 2.14, 3.4_

  - [x] 9.5 Verify the BATCH_RUN exploration case now passes
    - **Property 1: Expected Behavior** - BATCH_RUN subset
    - Re-run the same test from task 1
    - _Requirements: 2.14_

- [x] 10. Fix the remaining review items (design areas G.2 and G.3)

  - [x] 10.1 Add the confidence guard
    - `services/common/caps.py` with `assert_no_certainty(payload)`; apply `clamp_confidences(payload)` in both services only if the Property 8 test from task 2 finds a violation (check the legacy `rules.json` `confidence: 1.0` cannot reach any API)
    - _Bug_Condition: any payload value ≥ 1.0_
    - _Expected_Behavior: no certainty values_
    - _Preservation: 3.3_
    - _Requirements: 2.16, 3.3_

  - [x] 10.2 Fix history id collisions (R-2)
    - `services/prediction/engine.py`: history id becomes `hist-<ms>-<6 hex>`, still a string
    - Add a test that two ids made in the same millisecond differ
    - _Bug_Condition: two analyses finish in the same millisecond_
    - _Expected_Behavior: unique ids_
    - _Preservation: 3.2 id type unchanged; 3.7_
    - _Requirements: 1.16, 2.16, 3.2_

  - [x] 10.3 Back up `materials.json` before knowledge-editor writes (R-6)
    - `services/knowledge/kb.save_family_customization` writes a timestamped `.bak` first; behaviour otherwise unchanged
    - _Bug_Condition: in-place write without backup_
    - _Expected_Behavior: backup exists after every save_
    - _Preservation: 3.7 knowledge editor behaviour_
    - _Requirements: 1.16, 2.16, 3.7_

  - [x] 10.4 Add `--repair-shift` to `data_prep/phase1_prepare.py` (R-8)
    - Reuse `training/cri_row_cleaner`; default output unchanged
    - _Bug_Condition: isBugCondition(CRI_SOURCE_ROW)_
    - _Expected_Behavior: shifted rows repaired when the flag is set_
    - _Preservation: default output identical_
    - _Requirements: 1.16, 2.3, 2.16_

  - [x] 10.5 Replace tracebacks with missing-input messages (R-9)
    - `rule_engine/real_data.py`, `training/derive_knowledge.py`, `training/validate_loco.py` print a clear "missing input: data/EDS Consolidation.xlsx" message and exit non-zero
    - _Bug_Condition: input file not on disk_
    - _Expected_Behavior: clear message, no traceback_
    - _Preservation: behaviour unchanged when the file exists_
    - _Requirements: 1.16, 2.16_

  - [x] 10.6 Review the unreviewed modules (R-10) and record report-only items
    - Review `indirect_engine`, `isp`, `validation`, `backend/ingestion` line by line; fix each defect with a test where practical, or report it with a reason
    - Record R-4 (CRI complaints mapped to `CRIN.I.*`, not changed because it would regenerate CRIN artifacts) and R-7 (`csrf_exempt`, no auth, out of scope) as report-only
    - Write all findings and dispositions to `docs/review_findings.md`
    - _Bug_Condition: unreviewed module defects (1.16)_
    - _Expected_Behavior: each finding fixed or reported with a reason_
    - _Preservation: 3.6 extraction output unchanged; 3.9_
    - _Requirements: 1.16, 2.16, 3.6, 3.9_

- [x] 11. Verify the fix

  - [x] 11.1 Verify the bug condition exploration tests now pass
    - **Property 1: Expected Behavior** - Defective inputs get validated, rule-driven, renderable results
    - **IMPORTANT**: Re-run the SAME tests from task 1. Do NOT write new tests
    - Run `tests/test_bug_exploration.py` and `node --test tests/js`
    - CRI_VALIDATION may pass with `status: partial` when the raw CRI reports were not supplied in task 4.7
    - **EXPECTED OUTCOME**: Tests PASS (confirms the defects are fixed)
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.11, 2.12, 2.13, 2.14, 2.15, 2.16_

  - [x] 11.2 Verify the preservation tests still pass
    - **Property 2: Preservation** - Default-path behaviour is unchanged
    - **IMPORTANT**: Re-run the SAME tests from task 2. Do NOT write new tests
    - Check each preservation requirement explicitly:
      - 3.1: CRIN CV ≥ 89.6 / 87.0 / 92.3 / 84.0 with defaults (run the `slow` tests)
      - 3.2: API key/type superset of the snapshot
      - 3.3: no confidence ≥ 1.0; abstention kept
      - 3.4: FTIR excluded in datasets, validation, rule validation and the workbook
      - 3.5: default predictions equal the snapshot, except for components changed by corrections approved in task 8.5 or the engine switch approved in task 5.5 (list each exemption)
      - 3.6: extraction output equals the snapshot
      - 3.7: stored history, report, feedback, knowledge and user rows unchanged
      - 3.8: the 177 previously passing tests pass; legacy tests still skipped
      - 3.9: CRIN baseline artifacts byte-identical
    - **EXPECTED OUTCOME**: Tests PASS (confirms no regressions)
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 3.9_

- [x] 12. Checkpoint - Run the full suite, regenerate the workbook and report
  - Run `pytest -q` (including `slow`) and `node --test tests/js`; confirm 0 failures and that the production DB guard passes
  - Run `python manage.py run_historic_batch` with 5 folds to regenerate `outputs/historic_batch_latest.xlsx`
  - Report to the user: test counts (passed / skipped / failed), CRI grouped and hold-out metrics with `complete`/`partial` status and missing inputs, the weak-component hit@3 table versus baseline, CRIN CV metrics versus the 89.6 / 87.0 / 92.3 / 84.0 floor, rule corrections applied, flagged-row count, the workbook path, and the docs written (`docs/exploration_findings.md`, `docs/cri_engine_comparison.md`, `docs/rule_validation_<ws>.md`, `docs/ui_review.md`, `docs/review_findings.md`)
  - Ask the user if questions arise
