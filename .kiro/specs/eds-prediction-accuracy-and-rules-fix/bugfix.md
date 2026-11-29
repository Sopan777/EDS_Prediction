# Bugfix Requirements Document

## Introduction

DHATU BODH EDAX predicts the material family and the probable source component of contamination particles from EDS (EDAX) spectra, in two workspaces: CRI and CRIN. Several defects reduce the accuracy and usefulness of these predictions:

- **CRI accuracy.** The CRI prediction path has never been validated against historic analyst labels. A previous leave-one-complaint-out (LOCO) run gave component top-1 of 62.9% and top-3 of 95%. Some components score very low: Injector Body 25%, Armature Plate 14%, Armature Guide 0%, VFK Shim 0%.
- **No rule customization.** Users cannot choose or set the prediction rules. They cannot enable or disable rule families, edit element bands or thresholds, assign components to material families, set location priors or abstention thresholds, or choose between the historic model and the rule engine. Predictions therefore cannot follow user-defined rules.
- **UI defects.** Templates and JavaScript in both workspaces have not been reviewed. The CRIN results page does not reliably render the new particle-level payload (`particles`, `predictionModel`, `ruleEngine`, `candidateComponents` with notes and basis).
- **Families map to too many components.** Some material families list more components than the historic data supports. For example, CRIN-F4 (Cr-Mn steel) lists Magnet Core, Magnet Sleeve, Magnet Housing and Armature Plate. Historic reports also attribute Injector Body (42CrMo4) to that chemistry. The family and component rules in both workspaces have never been validated rule by rule against historic data.
- **No batch test or Excel export.** There is no batch test over all historic data, and no Excel export of predicted versus analyst-labelled results.
- **Other project issues.** Seven pytest failures are caused only by unmigrated databases ("no such table"). `pytest-django` is missing from the requirements. Other modules have not been checked for defects.

Constraints that apply to every clause below:

- FTIR reports are ignored everywhere.
- All validation uses real labelled historic data with report- or complaint-grouped splits, so no complaint appears in both training and test data.
- Abstention and candidate lists are kept, and no prediction reports a confidence of 1.0.
- The existing API contracts used by `results.js` and `analyzer.js` are not broken.

The work already finished for the CRIN historic dataset, the CRIN particle model and the CRIN validation is the baseline. It is not redone.

## Bug Analysis

### Current Behavior (Defect)

**CRI prediction accuracy**

1.1 WHEN a CRI particle spectrum belongs to a historically labelled complaint and is predicted under a complaint-grouped split THEN the system has no historic-label validation result for CRI, so CRI accuracy against analyst labels is unknown.

1.2 WHEN a CRI particle comes from Injector Body, Armature Plate, Armature Guide or VFK Shim THEN the system ranks the correct component first in only 25%, 14%, 0% and 0% of cases respectively.

1.3 WHEN CRI historic source rows contain binary garbage in their text fields, columns shifted by one (for example, the In column holds the C value), or zero spectra THEN the system has no defined way to clean or exclude them, so they can corrupt CRI validation or training.

1.4 WHEN CRI raw report files are not on disk THEN the system has no defined fallback, and CRI validation either cannot run or runs silently on incomplete data.

**Rule customization**

1.5 WHEN a user wants to enable or disable a rule family, edit an element band or threshold, change which components belong to a material family, set location priors, set abstention thresholds, or choose between the historic model and the rule engine THEN the system offers no option to do so.

1.6 WHEN a user changes the knowledge files by hand THEN the system does not validate the input (for example, min greater than max, negative wt%, unknown element, unknown component, or a probability outside [0, 1]), and an invalid rule can break or silently distort predictions.

1.7 WHEN rule settings would need to persist across server restarts and apply per workspace (CRI or CRIN) THEN the system has no persistence for them and no record of which rule set produced a given prediction.

**UI**

1.8 WHEN a CRIN analysis returns the particle-level payload (`particles`, `predictionModel`, `ruleEngine`, `candidateComponents` with notes and basis) THEN the results page does not reliably render these fields, and they show as missing, empty or wrongly formatted.

1.9 WHEN a user opens the analyzer, results, history, reports, knowledge, settings, users or gates pages in either workspace THEN some pages have UI defects that have not been identified or fixed, such as broken links, JavaScript errors, fields that fail to render, inconsistent workspace navigation, or controls that do nothing.

**Material family to component mapping**

1.10 WHEN a particle is classified into a material family that lists many components, such as CRIN-F4 Cr-Mn steel, THEN the system offers a long, loosely ranked component list that includes components the historic data rarely or never attributes to that family.

1.11 WHEN historic data attributes a component to a chemistry that is missing from that family's component list, such as Injector Body (42CrMo4) under Cr-Mn or Cr-Mo steel, THEN the system never suggests that component for the family.

1.12 WHEN a material family or component rule exists in the CRIN or CRI knowledge base THEN the system has no per-rule validation result that shows the rule's support, precision and hit rate against historic labels.

1.13 WHEN historic spectrum rows carry a component label taken from the report text that contradicts the measured chemistry (for example, Valve Piece rows with HSS composition, or Armature Plate rows with stainless-steel composition) THEN the system treats those labels as ground truth, which biases rule validation and pruning.

**Batch testing and Excel export**

1.14 WHEN a user wants to test predictions on all uploaded historic data THEN the system provides no batch run covering both workspaces and no Excel workbook of the results.

**Other project issues**

1.15 WHEN the test suite runs on a fresh checkout THEN 7 tests fail with "no such table" because the test databases are not migrated, and `pytest-django` is missing from the requirements.

1.16 WHEN other modules (ingestion, services, apps, indirect_engine, isp, validation, data_prep) run THEN they may contain defects that have not been found because they were never checked.

### Expected Behavior (Correct)

**CRI prediction accuracy**

2.1 WHEN a CRI particle spectrum belongs to a historically labelled complaint and is predicted under a complaint-grouped split THEN the system SHALL produce a CRI validation report from analyst labels. The report SHALL give family accuracy, component hit@1, component hit@3 and per-component recall, measured the same way as the CRIN validation.

2.2 WHEN a CRI particle comes from Injector Body, Armature Plate, Armature Guide or VFK Shim THEN the system SHALL raise component hit@3 for each of these components above its current baseline under the same grouped validation, without lowering overall CRI component hit@3 below 95%. WHEN a component has too few historic samples to measure THEN the system SHALL report it as "insufficient data" and SHALL NOT claim an accuracy figure for it.

2.3 WHEN CRI historic source rows contain binary garbage, shifted columns or zero spectra THEN the system SHALL repair the shifted columns where the shift can be detected without ambiguity, SHALL exclude rows it cannot repair, and SHALL report how many rows were repaired and how many were excluded, with reasons.

2.4 WHEN CRI raw report files are not on disk THEN the system SHALL state which inputs are missing, SHALL validate on the CRI data that is available while marking the result as partial, and SHALL ask the user for the raw CRI reports instead of inventing labels.

**Rule customization**

2.5 WHEN a user opens the rule settings for a workspace THEN the system SHALL let the user:

- enable or disable rule families
- edit element bands and thresholds
- add or remove components in each material family
- set location priors
- set abstention thresholds
- choose the prediction engine: historic model, rule engine, or a combination

Every subsequent prediction in that workspace SHALL follow the saved settings.

2.6 WHEN a user saves rule settings THEN the system SHALL validate them on the server and SHALL reject invalid values with a field-level error message. Invalid values include min greater than max, wt% outside 0 to 100, unknown elements or components, probabilities outside [0, 1], and an empty enabled rule set. Rejected values SHALL NOT be applied.

2.7 WHEN rule settings are saved THEN the system SHALL persist them per workspace across restarts and SHALL let the user reset them to the shipped defaults. Each prediction result SHALL record the identifier or version of the rule set and the engine that produced it.

**UI**

2.8 WHEN a CRIN analysis returns the particle-level payload THEN the results page SHALL render, for each particle:

- the predicted family
- the ranked `candidateComponents` with their notes and basis
- the `predictionModel` and `ruleEngine` outputs
- abstention states

A field that is missing or empty SHALL be shown as "not available", and the page SHALL NOT throw a JavaScript error.

2.9 WHEN a user opens any page in either workspace THEN the page SHALL load without server or JavaScript console errors. Its links and controls SHALL work, and navigation SHALL stay in the current workspace. Each UI defect found SHALL be listed together with its fix.

**Material family to component mapping**

2.10 WHEN a particle is classified into a material family THEN the system SHALL suggest only components that are supported by historic labelled data or by a documented, analyst-confirmed material specification for that family. The components SHALL be ordered by how often the historic data attributes each one to the family. Unsupported components SHALL be removed or moved to a clearly marked low-prior tier.

2.11 WHEN historic data attributes a component to a family's chemistry with enough support, as with Injector Body (42CrMo4) under Cr-Mo/Cr-Mn steel, THEN the system SHALL include that component in the family's candidate list with a prior based on the historic data.

2.12 WHEN rule validation runs THEN the system SHALL produce a per-rule validation report covering every material family and every component rule in both workspaces. For each rule it SHALL report support, precision, recall and hit rate, the action taken (kept, corrected, pruned, or added), and the evidence for that action.

2.13 WHEN a historic spectrum row's component label contradicts its measured chemistry THEN the system SHALL flag the row as a probable label/chemistry mismatch. The system SHALL exclude flagged rows from rule pruning decisions and SHALL list them in the validation report for analyst review.

**Batch testing and Excel export**

2.14 WHEN a user runs the batch test on all historic data THEN the system SHALL run predictions for every labelled CRI and CRIN particle using complaint-grouped splits. It SHALL export one Excel workbook with these sheets:

- per-particle predicted family and components versus the analyst label
- per-family metrics
- per-component metrics
- the rule validation results
- the confusion matrix
- excluded and flagged rows

FTIR reports SHALL be excluded from the run.

**Other project issues**

2.15 WHEN the test suite runs on a fresh checkout THEN the test databases SHALL be created and migrated automatically and `pytest-django` SHALL be listed in the requirements, so the 7 "no such table" failures no longer occur.

2.16 WHEN the other modules are reviewed THEN each defect found SHALL be fixed, or reported with a reason if it is left unfixed, and the fixes SHALL be covered by tests where practical.

### Unchanged Behavior (Regression Prevention)

3.1 WHEN a CRIN particle is predicted with default rule settings THEN the system SHALL CONTINUE TO meet or exceed the current complaint-grouped CV results: family accuracy 89.6%, component hit@1 87.0%, hit@3 92.3%, and first-listed source 84.0%.

3.2 WHEN the analyzer or results pages call the existing CRI and CRIN API endpoints THEN the system SHALL CONTINUE TO return every field that `results.js` and `analyzer.js` currently consume, with the same names and types. New fields SHALL only be added alongside the existing ones.

3.3 WHEN a prediction is uncertain THEN the system SHALL CONTINUE TO abstain or return a ranked candidate list, and SHALL CONTINUE TO never report a confidence of 1.0.

3.4 WHEN historic reports are ingested, validated or batch tested THEN the system SHALL CONTINUE TO exclude FTIR reports.

3.5 WHEN no user rule settings have been saved THEN the system SHALL CONTINUE TO use the shipped default rules and give the same predictions it gave before this change, except where a default rule was corrected under 2.10 to 2.12.

3.6 WHEN existing EDS documents (PDF, DOCX or DOC converted through Word) are uploaded THEN the system SHALL CONTINUE TO extract spectra and sites as before.

3.7 WHEN users manage history, reports, feedback, knowledge or user accounts in either workspace THEN the system SHALL CONTINUE TO support those functions without changes to their stored data.

3.8 WHEN tests that currently pass are run THEN they SHALL CONTINUE TO pass.

3.9 WHEN the existing CRIN historic dataset and model artifacts are used THEN the system SHALL CONTINUE TO use them as the baseline and SHALL NOT need them to be regenerated. These artifacts are `crin_sites.csv`, `crin_spectra.jsonl`, `crin_historic_model.json` and `crin_validation.json`.
