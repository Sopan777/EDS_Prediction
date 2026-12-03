# Exploration findings (task 1, unfixed code)

See the [prediction accuracy and rules fix](../plans/eds-prediction-accuracy-and-rules-fix/bugfix.md)
for the problem description. The counterexamples below were found before
any engine change. To reproduce the diagnostics, run the following commands.

```
python -m pytest tests/test_bug_exploration.py -q -p no:cacheprovider
node --test tests/js
python training/build_cri_historic_dataset.py
python training/explore_bug_conditions.py   # writes data/historic/exploration_diagnostics.json
```

## 1. Exploration test results (Property 1, expected to fail)

`tests/test_bug_exploration.py`: 13 failed, 0 passed.
`tests/js/bug_exploration.test.mjs`: 3 failed, 0 passed.

| Kind | Test | Counterexample on the unfixed code |
|---|---|---|
| CRI_VALIDATION (1.1, 1.4) | `test_cri_validation_report_is_complaint_grouped` | `data/historic/cri_validation.json` does not exist. No grouped CRI validation exists anywhere. |
| CRI_PARTICLE (1.2) | `test_cri_weak_components_beat_grouped_baseline` | No engine comparison exists. |
| CRI_SOURCE_ROW (1.3) | `test_cri_source_row_column_shift_is_repaired`, `..._garbage_and_zero_...` | `training.cri_row_cleaner` does not exist; the `CRI.Z. 25-09` row would be used as Mn 95.36 % steel. |
| RULE_EDIT (1.5-1.7) | `test_rule_set_disabling_a_family_changes_cri_prediction` | No way to pass a rule set; no test database to run it against (`pytest-django` missing). |
| RULE_EDIT (1.6) | `test_rule_set_min_greater_than_max_is_rejected_with_field_path` | `apps.rules` does not exist; nothing validates `{"Cr": {"min": 2.2, "max": 0.6}}`. |
| RESULT_RENDER (1.8) | JS `RESULT_RENDER: CRIN particle payload is rendered` | `results.js` renders the payload without throwing, but `particles[0].candidateComponents[0].notes`, `predictionModel` and `ruleEngine` never appear in the output. |
| PAGE_LOAD (1.9a) | JS `a CRIN analysis does not appear on the CRI results page` | Running the real `analyzer.js` flow with the CRIN page globals stores the result under both `dhatu_bodh_crin_prediction_result` and `DHATU_LATEST_PREDICTION`; the CRI results page then renders "Cr-Mn Case-Hardening Steel" from the CRIN analysis. |
| PAGE_LOAD (1.9b) | JS `CRIN "Re-Predict All" posts to the CRIN analyze endpoint`, `test_crin_results_page_repredicts_against_crin_endpoint` | `repredictAllSpectra` posted to `/api/analyze` with `ANALYZE_API_URL=/api/crin/analyze` set; `templates/crin/results.html` sets no analyze URL. |
| PAGE_LOAD (1.9c) | `test_legacy_crin_history_row_is_listed` | Cannot seed a test row without test databases. Direct call (no DB write) of `_reconstruct_full_result_from_crin_history` on a legacy row raises `TypeError: predict_single_crin_spectrum_full() got an unexpected keyword argument 'spec_meta'`, which `crin_history_view` swallows with `except Exception: pass`, so the row is dropped from the history payloads. |
| FAMILY_RULE (1.10) | `test_crin_rule_engine_ranks_injector_body_for_cr_mn_particles` | Of 468 spectra from Cr-Mn particles whose analyst lists INJECTOR_BODY first and which the rule engine classifies as CRIN-F4, INJECTOR_BODY is in the top 3 for 8 (1.7 %). |
| FAMILY_RULE (1.12) | `test_crin_rule_validation_covers_every_family_and_component` | `data/historic/rule_validation_crin.json` does not exist. |
| LABELLED_ROW (1.13) | `test_hss_valve_piece_rows_are_flagged` | The precondition holds (10 HSS-level `Valve piece` rows found); no flagged-row list exists. |
| BATCH_RUN (1.14) | `test_historic_batch_workbook_exists_with_required_sheets` | `outputs/historic_batch_latest.xlsx` does not exist. |
| TEST_RUN (1.15) | `test_test_databases_are_migrated_per_workspace` | No `pytest.ini`, `pytest-django` not installed, no `TEST.NAME`, `database.py` has no `_db_path()`. |

`pytest -q` on the unfixed code (excluding the new exploration file):
**177 passed, 159 skipped, 7 failed**, all 7 with
`django.db.utils.OperationalError: no such table: django_session`:
`test_crin_engine.py::test_crin_database_isolation`, the three tests in
`test_django_app.py`, `test_docx_extraction.py::test_api_predict_endpoints_with_docx`,
`test_indirect_engine.py::test_indirect_predict_api_and_analyze_integration`,
`test_isp_engine.py::TestPhase8RuntimeAndDjangoEndpoints::test_django_v2_predict_and_reconciliation_endpoints`.

Extra observation: the suite writes analysis rows into the production
`spectral_lab.db` (every `run_prediction` call persists history). A copy of
both databases was taken before running anything:
`backups/spectral_lab.20261120_101033.db` and `backups/crin_lab.20261120_101033.db`.
The production `crin_lab.db` is **0 bytes**: the CRIN migrations were never
applied to it, so CRIN history and audit writes currently fail silently
(recorded as R-11 in `docs/review_findings.md`).

## 2. Diagnostics (design "Exploratory Bug Condition Checking" 1-3)

### 2.1 Shift detection (item 3) - hypothesis confirmed, with a correction

| File | Spectra | `In` non-empty | Pass shift test, export column order | Pass shift test, atomic-number order | Ambiguous | Mn > 50 % before repair |
|---|---|---|---|---|---|---|
| `EDS_Internal_Report_Particle_Dataset(2).csv` | 188 | 184 | 128 | **184** | 0 | 53 |
| `eds_spectra_clean(1).csv` | 575 | 299 | 196 | **299** | 0 | 106 |

The shift is by exactly one column, as hypothesised. **Correction:** the
values must be moved along the *report's own* column order, not along the
export's column order. The EDS software lists elements by atomic number, and
the export merged the reports' columns into a fixed order (`In, C, O, Mn, Fe,
P, Cr, Zn, Si, ...`) in which Si and Cr come after Fe. Example (row 82 of
`eds_spectra_clean`): `In=0.25, Mn=98.74, Fe=100.0, Cr=0.83, Si=0.18`. Along
the export order the last value is Si 0.18, so the shift test fails. Along the
atomic-number order (`In, Si, Cr, Mn, Fe`) it reads `Si=0.25, Cr=0.18, Mn=0.83,
Fe=98.74, Total=100.0`, which sums to 100.0 and is a plain carbon steel. With
the atomic-number order every `In`-non-empty spectrum passes; with the export
order 159 of 483 would have been dropped as ambiguous. `training/cri_row_cleaner.py`
uses the atomic-number order (`SHIFT_ORDER`).

### 2.2 CRI grouped baseline (item 1) - root cause 2 partly refuted, and the data is too thin

`rule_engine` on the cleaned tabular CRI particles (raw-report hold-out
excluded), complaint-grouped folds `md5(report_id) % 5`:

| Metric | Value |
|---|---|
| Particles with spectra | 338 |
| Particles with a component label | 62 |
| comp hit@1 / hit@3 | 0.726 / 0.839 |
| Particles with a family label | 150 |
| family accuracy | 0.48 |

Per first-listed component (MIN_EVAL_SUPPORT = 5):

| Component | n | hit@1 | hit@3 |
|---|---|---|---|
| MAGNET_CORE | 46 | 0.978 | 0.978 |
| CRI_INJECTOR_BODY | 11 | 0.000 | 0.545 |
| NR_NUT | 3 | insufficient data | |
| IC_STUD, VALVE_PIECE | 1 each | insufficient data | |
| ARMATURE_PLATE, ARMATURE_GUIDE, VFK_SHIM | **0** | insufficient data | |

The historic CRI data the user supplied has **no labelled particle with
spectra for Armature Plate, Armature Guide or VFK Shim**. The tabular label
cells name them only 4, 4 and 0 times, always on sites without spectra. Of
the four weak components only CRI_INJECTOR_BODY can be measured (n = 11).
The leave-one-spectrum-out figures in `validation/results/validation_summary.md`
came from the component reference workbook, not from complaints.

### 2.3 Same-steel tie (item 2) - hypothesis refuted

For F1a/F2 particles where the analyst's first component is ranked but not
first (11 cases), the fingerprint compatibility gap between the top-ranked
component and the analyst's component is **never below 0.05** (smallest
0.056, median 0.258). 2 further misses do not rank the analyst component at all.

**Counter-hypothesis:** the misses are not near-ties but a systematic bias.
In 10 of the 13 F1a/F2 misses the analyst lists CRI_INJECTOR_BODY first, and
the fingerprint ranking puts a small part from the same steel on top instead:
DOWEL_PIN (6 reference spectra) in 5 cases, VALVE_NUT in 3, VFK_SHIM and
ARMATURE_BOLT once each. Those fingerprints are built from few spectra and
sit closer to a clean plain-carbon reading than the CRI Injector Body
fingerprint does. The ranking has no information about where the particle
was found or how often analysts have named each part, which is what they use.
This still points to history-based priors (design B.1), but the expected gain
comes from correcting a bias, not from breaking ties.

### 2.4 Additional finding: CRI rule engine abstains on "Iron" particles

67 of the 89 particles that analysts label "Iron" / "Iron base" / "Plain C
steel" (CRI family F1a) get `unknown` from the CRI rule engine. These spectra
carry only C, O and Fe (e.g. `{O: 3.2, Fe: 96.8}`). `score_family` computes
F1a's evidence as the share of F1a discriminators measured; with no Mn/Cr/Si
reading it is 0, so compatibility is 0.0 and the decision is `unknown`. This
is the engine's deliberate abstention rule ("cannot confirm without the
discriminating elements"), so it is not changed under 3.5. It is the main
reason the grouped CRI family accuracy is 0.48. The CRI particle model
(task 5) is evaluated on these particles, and any change to the default
decision is put to the user at task 5.5.

### 2.5 Additional finding: a CRIN report in the CRI hold-out folder

`data/reports/0Km CRI.I. 26-96 ... .docx` is named CRI but its header says
complaint `CRIN.I. 26-96`, report `CC-CRIN-QMM2-KZ261018`. The dataset
builder excludes it from CRI as `excluded:not_cri`. The CRI raw-report
hold-out therefore has 4 complaints, not 5 (26-108, 26-130, 26-146, 26-189).

### 2.6 FAMILY_RULE detail - hypothesis 1.10 partly refuted

The design expected that INJECTOR_BODY is "never suggested" by the CRIN rule
engine for Cr-Mn particles. On the unfixed code `predict_crin_spectrum`
does list it for 459 of 468 such spectra, but always after the four CRIN-F4
components (rank 4 in 451 cases), because candidates outside the family list
are appended after the family's own components. The defect is the ranking
(INJECTOR_BODY in the top 3 for 1.7 %), not total absence. The exploration
test was written against the top-3 behaviour.

### 2.7 LABELLED_ROW detail

`CRIN_Spectra_Consolidation.csv` has 54 `Valve piece` rows; 10 of them (all
from complaint `CRIN.I. 23-89`, Sr No 256-272) carry W 3.6-8.0 %, Mo 3.1-5.2 %,
V 0.8-3.0 %, Cr 2.8-4.1 % on a metal basis. That is HSS (S6-5-2 type), not
100Cr6 valve-piece steel.

## 3. Preservation baseline (task 2)

Snapshots: `tests/data/baseline_snapshots/` (written by
`tests/tools/capture_baseline.py --passing` against temporary copies of the
databases in `.pytest_dbs/capture/`). On the unfixed code
`tests/test_preservation.py` gives 10 passed and 5 xfailed:

* 4 xfailed tests need migrated test databases (`[NOTRUN]` until task 3, so
  nothing is written to the production databases).
* 1 xfailed test is a real counterexample for Property 8 found by Hypothesis:
  `predict_crin_particle([{"Fe": 1.0}])` returns `components[0].share == 1.0`
  when the predicted class has a single candidate component. `share` is a
  within-class share used for display ratios, but the property forbids any
  `share` of 1.0. The confidence guard is task 10.1.

The Property 8 check reads integer `confidence` values as percentages
(the CRI candidate `confidence` is `round(compatibility * 100)`, part of the
API contract kept by 3.2) and does not check composition percentages such as
`alloyTotalPct`, which are measurements. Requirement 3.7 is checked as "no
column added or removed and no stored row lost", because the snapshot is of
the live production files and normal use adds rows.

CRIN CV with defaults on the unfixed code: family 0.896, hit@1 0.8696,
hit@3 0.9231, first@1 0.8395 (equal to the 3.1 floor).
