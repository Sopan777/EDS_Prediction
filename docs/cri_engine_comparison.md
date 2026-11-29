# CRI engine comparison (design B.3)

Reproduce:

```
python training/build_cri_historic_dataset.py
python training/build_cri_historic_model.py
python training/evaluate_cri_historic.py --compare     # writes data/historic/cri_validation.json
```

## Data used (status: partial)

Only the historic data the user supplied is used. CRI validation is
`"status": "partial"`: the raw CRI report folders (`CRI/0 Km`, `CRI/Field`,
`CRI/0 Km/Direct`) are not available, so 223 of 229 complaints come from the
tabular exports only (`missing_inputs.raw_reports` lists them).

| Item | Count |
|---|---|
| CRI sites after cleaning | 705 (348 with spectra) |
| Spectra | 568 (295 repaired column shifts, 3 dropped out-of-range, 0 ambiguous) |
| Particles with a family label and spectra (CV set) | 150 |
| Particles with a component label and spectra (CV set) | 62 |
| Raw-report hold-out | 8 particles from 4 complaints (26-108, 26-130, 26-146, 26-189), family labels only |
| Leakage check | 0 reference spectra overlap the evaluation spectra |

## Complaint-grouped 5-fold CV (`md5(report_id) % 5`)

| Engine | Family acc. | Abstain rate | comp hit@1 | comp hit@3 | first@1 |
|---|---|---|---|---|---|
| `rule_engine` (shipped, baseline) | 0.480 | 0.460 | 0.726 | 0.839 | 0.726 |
| `historic_model` (CRI particle model) | **0.807** | 0.053 | 0.677 | **0.952** | 0.677 |
| `combined` (rule family + historic re-rank, alpha = 0.75 chosen in every fold) | 0.480 | 0.460 | **0.823** | 0.839 | **0.823** |

Per first-listed component (components with fewer than 5 labelled particles
are "insufficient data"):

| Component | n | rule_engine hit@1 / hit@3 | historic_model | combined |
|---|---|---|---|---|
| MAGNET_CORE | 46 | 0.978 / 0.978 | 0.652 / 1.000 | 0.978 / 0.978 |
| CRI_INJECTOR_BODY | 11 | 0.000 / 0.545 | 0.818 / 0.818 | 0.545 / 0.545 |
| ARMATURE_PLATE | 0 | insufficient data | insufficient data | insufficient data |
| ARMATURE_GUIDE | 0 | insufficient data | insufficient data | insufficient data |
| VFK_SHIM | 0 | insufficient data | insufficient data | insufficient data |
| NR_NUT, IC_STUD, VALVE_PIECE | 3, 1, 1 | insufficient data | | |

Per family (correct / labelled): the rule engine abstains on 67 of 88 F1a
"Iron / plain carbon" particles because their spectra carry only C, O and Fe
(see docs/exploration_findings.md 2.4). The historic model classifies 66 of
the 88 correctly; on F1b it gets 18/22 against the rule engine's 19/22.

## Raw-report hold-out (never in a training fold)

| Engine | Family acc. (8 particles) |
|---|---|
| rule_engine | 0.875 |
| historic_model | 0.750 |
| combined | 0.875 |

The hold-out reports have no injector-source label that maps to a CRI
fingerprint id ("DGV Bushing" has no CRI fingerprint; the PDF label rows were
not found), so no component metric is available on the hold-out.

## B.3 acceptance rule

`combined` becomes the CRI default only if (a) hit@3 of each weak component
is above its grouped `rule_engine` baseline or is insufficient data, and
(b) overall hit@3 >= 0.95 and not below the grouped baseline.

| Check | Result |
|---|---|
| CRI_INJECTOR_BODY hit@3 above baseline | **fails** (0.545 = 0.545) |
| ARMATURE_PLATE / ARMATURE_GUIDE / VFK_SHIM | insufficient data (n = 0) |
| Overall hit@3 >= 0.95 | **fails** (0.839) |
| Accept `combined` as default | **no** |

Why `combined` does not lift Injector Body hit@3: it only re-ranks the rule
engine's candidates that pass the fingerprint gate (compatibility >= 0.15).
`combined` moves Injector Body to first place in 6 of the 11 particles
(hit@1 0 -> 0.545). In 4 of the 11 the CRI Injector Body fingerprint scores
below the gate (0.0, 0.03, 0.06, 0.07); in 2 of those the rule engine had
still listed it third, and the gate removes it, which cancels the gain at
rank 3. The 11th particle is labelled Zn-coated (F8a), where Injector Body is
not a candidate at all.

**Result:** the CRI default engine stays `rule_engine` (requirement 3.5).
`historic_model` and `combined` are available as engine choices in the rule
settings (C.6).

## Target for 2.2

The 95 % hit@3 figure came from leave-one-spectrum-out on the component
reference workbook. The complaint-grouped baseline on the historic labels is
0.839, so 95 % cannot be checked against the baseline honestly with this
data. On the data available:

* `historic_model` reaches 0.952 hit@3 and lifts CRI_INJECTOR_BODY from
  0.545 to 0.818 and family accuracy from 0.48 to 0.81, but lowers hit@1 from
  0.726 to 0.677 (Magnet Core is often ranked second).
* `combined` lifts hit@1 to 0.823 without touching the family decision, but
  leaves hit@3 at 0.839.
* Armature Plate, Armature Guide and VFK Shim cannot be validated: the
  supplied data has no labelled particle with spectra for them.

Decision recorded (task 5.5, confirmed by the user):

* `rule_engine` stays the default CRI engine, because the B.3 rule fails for
  the alternatives. `historic_model` and `combined` remain selectable in the
  rule settings.
* The target for requirement 2.2 is to improve on the complaint-grouped
  baseline (0.839 overall hit@3). The 95 % figure is not claimed.
* Components without enough data (Armature Plate, Armature Guide, VFK Shim)
  are reported as "insufficient data".

Nothing in the shipped defaults has changed.
