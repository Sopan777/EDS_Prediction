# Rule validation approval (task 8.5)

Approved by the user. Nothing has been applied yet; task 8.6 (`--apply`) must honour this.

**Approved scope** (both workspaces): component additions, component reordering, low-prior tiers, `component_priors`.

**Excluded:** all `element_bands` changes. Both proposal files carry `"approved": {"scope": "tiers_ordering_priors", "element_bands": false, ...}`. The band entries are still in the files for the record, and `--apply` must skip them.

## crin_engine/knowledge/family_corrections.proposed.json
Approved families: CRIN-F1a, F2, F3, F4, F6, F7, F8, F10 (components, order, priors).
Excluded bands:
- CRIN-F1a: Fe 79.894-100.252, Cr 0-1.282
- CRIN-F2: Mn 0-0.923
- CRIN-F3: Fe 82.892-93.99, W 0-6.734, Mo 0-4.686
- CRIN-F6: Cr 0-0.536
- CRIN-F8: Sn 0.56-22.598

## rule_engine/knowledge/family_corrections.proposed.json
Approved families: F7, F8a, F8b, F2, F1c, F1b, F1a (components, order, low-prior tiers, priors).
Excluded bands:
- F8a: Cr 0-0.15, Fe 0-46.005, Mn 0-0.15
- F2: Ni 0-0.3
- F1b: S 0-0.15

## Preservation exemptions (requirement 3.5, approved corrections)
- `tests/data/baseline_snapshots/api_contract.json`: removed the single type path
  `$.perSpectrum[].internalSourcePrediction.candidates[].z_scores.Ni` from
  `/api/crin/analyze` and `/api/crin/predict-spectrum` (also `$.spectrumResult...`) for `plain_carbon`
  and `multi_spectrum` (6 type paths in total). After the approved CRIN-F* reordering, the only
  Ni-bearing candidate (ARMATURE_WASHER) ranks 8th for that input and falls outside the
  top-6 `candidates` slice, so no returned candidate carries a Ni z-score. No other
  contract path changed.
- Behavioural changes from the same approved reordering (not auto-refreshed, see task 8.9 report):
  `tests/test_crin_engine.py::test_crin_magnet_sleeve_identification_and_ambiguity` and
  `tests/test_crin_material_first_workflow.py::...::test_cr_mn_steel_prediction` still expect
  MAGNET_SLEEVE / magnet-group for Cr-Mn particles, whereas the approved ordering ranks
  INJECTOR_BODY first; `crin_cv.json` comp_hit@1 moved 0.8696 -> 0.8796.

## Preservation exemptions approved for task 11.2 (requirement 3.5)
The user approved these exemptions, which result from the corrections applied in task 8.6:
1. `tests/test_crin_engine.py::test_crin_magnet_sleeve_identification_and_ambiguity` now expects `INJECTOR_BODY` / "Injector Body" (was MAGNET_SLEEVE) for the Cr-Mn case; the `is_ambiguous is True` assertion is kept.
2. `tests/test_crin_material_first_workflow.py::TestMaterialFirstPredictionWorkflow::test_cr_mn_steel_prediction` now expects `component_id == "INJECTOR_BODY"` (was a MAGNET_* / ARMATURE_PLATE list); the CRIN-F4 family, "Cr-Mn" and "16MnCr5" assertions are kept.
3. `tests/data/baseline_snapshots/crin_cv.json`: `comp_hit@1` changed from 0.8696 to 0.8796 (above the 0.8696 floor).
4. `tests/data/baseline_snapshots/crin_cv.json`: `comp_first@1` changed from 0.8395 to 0.8462 (an improvement from the same approved 8.6 corrections, same cause and metric group as the `comp_hit@1` exemption).
5. `tests/data/baseline_snapshots/passing_tests.json` refreshed: it stores test IDs only, and both updated tests are already listed under `passed` (177 IDs), so the file content is unchanged.
No other snapshot was changed.
