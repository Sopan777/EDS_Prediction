# CRI engine comparison (design B.3)

Reproduce:

```
powershell -File training/convert_doc_to_docx.ps1   # raw .doc -> data/cri_reports_docx (Word COM, once)
python training/build_cri_historic_dataset.py
python training/build_cri_historic_model.py         # writes rule_engine/knowledge/cri_historic_model.json
python training/evaluate_cri_historic.py --compare  # writes data/historic/cri_validation.json
```

## Data used (status: partial)

The raw CRI analyst reports supplied in `C:\Users\A\Downloads\DATA\Data\CRI`
(`0 Km`, `0 Km/Direct`, `Field`, `Indirect`, `Other`) were converted with Word
COM into `data/cri_reports_docx/CRI/...` (527 .docx); the 13 PDF reports were
copied into the same tree. The folder is gitignored. A raw report supersedes
the tabular export rows of the same particle. FTIR reports are excluded.

CRI validation stays `"status": "partial"`: 7 of 257 complaints still come
only from the tabular exports because no raw report was found for them:
CRI.I.24-83, 25-47, 25-51, 25-53, 26-122, 26-82, and one row whose source file
name has no parsable report number (`0Km CRI.I. 25136 Particle at Bar Filter`).
One PDF has no extractable EDS table (`Field CRI.I. 24-127 Particle at Nozzle
Inlet (FML) ....14.pdf`).

| Item | Count |
|---|---|
| CRI particles after cleaning | 1020 (987 with spectra) |
| Spectra | 2696 |
| Complaints | 257 |
| Excluded rows | 66 FTIR, 57 duplicates, 20 CRIN reports in the CRI folder, 723 tabular rows superseded by a raw report |
| Particles with a family label and spectra (CV set) | 713 |
| Particles with a component label and spectra (CV set) | 281 |
| Raw-report hold-out | 4 particles from 2 complaints (CRI.I.26-108, 26-189) |
| Leakage check | 0 reference spectra overlap the evaluation spectra |

### Label mapping added for the raw reports (`rule_engine/historic_labels.py`)

* New class `CRMN` (Cr-Mn case-hardening steel, e.g. 20MnCr5), learned by the
  particle model only; the rule engine has no CRMN family and maps it to F1b or
  abstains.
* `EXTERNAL` covers dirt, dust, deposits, calcium, oxides, Ni plating and
  "metal matrix" labels. The model reports it as "Non-injector material
  (external source)".
* Components named in reports that have no CRI fingerprint are kept as
  historic-only ids: NOZZLE_BODY, NOZZLE_NEEDLE, NOZZLE_NUT, MAGNET_NUT,
  DGV_BUSHING, VALVE_BALL, VSS, RETAINING_SCREW, EDGE_FILTER, FIXING_PIN.
  "Inlet connector" maps to IC_STUD; seal ring and copper washer/shim map to
  CRI_SEALING_RING; Sl48 maps to F1b; brass maps to F6a.
* "Nil", "--" and "---" in the source column are explicit "no injector
  source" labels (as in CRIN). They count in the component priors but are not
  shown as a ranked component; the share is reported as
  `no_direct_source_share`.

## Accuracy changes of 2026-12-01 (second pass)

Each change was kept only because complaint-grouped CV improved:

1. **Label fix:** "Carbon base" (threads, flakes, filter-paper lint) was mapped
   to F1a (plain carbon steel). The spectra are C/O with no metal, and the
   CRIN mapping already reads it as non-metallic, so it now maps to
   `EXTERNAL`. "Carbon base steel" stays F1a. This moved 37 particles from F1a
   to EXTERNAL; the rule-engine baseline changes with it (0.568 -> 0.620).
2. **Rule-band prototypes only for classes without data:**
   `MIN_PARTICLES_DATA` 15 -> 1. The broad materials.json bands of F8b, F1b
   and F1c pulled plain-carbon particles away (27 F1a particles were called
   F8b). Family 0.832 -> 0.875.
3. **Within-class component re-rank by composition**
   (`component_prototypes` in the model, `COMPONENT_COMPOSITION_WEIGHT` = 3.5):
   the historic component prior is multiplied by how close the particle is to
   the historic particles of each component. hit@3 0.808 -> 0.868; Magnet Core
   hit@3 0.825 -> 0.930.
4. **Zn coating / Pb inclusions:** when the model abstains on a steel particle
   with Zn or Pb, it scores the substrate again with them removed (the CRIN
   model already does this for Zn) and keeps that answer only if it is not
   "unknown". Family 0.875 -> 0.879, hit@3 0.868 -> 0.875.

Tried and not kept: location-prior weight 0.25 and 1.0 (0.5 is best for
family accuracy); composition weight 5 and above (hit@3 equal at 5, lower at 8).

## Complaint-grouped 5-fold CV (`md5(report_id) % 5`)

| Engine | Family acc. | Abstain rate | comp hit@1 | comp hit@3 | first@1 |
|---|---|---|---|---|---|
| `rule_engine` (baseline) | 0.620 | 0.279 | 0.303 | 0.434 | 0.256 |
| `historic_model` (CRI particle model alone) | 0.877 | 0.020 | 0.762 | 0.872 | 0.630 |
| `combined` (rule family + historic re-rank, alpha = 0.75) | 0.620 | 0.279 | 0.530 | 0.566 | 0.413 |
| `historic_with_fallback` (shipped default) | **0.879** | **0.013** | **0.765** | **0.875** | **0.634** |

First pass (same data, before the changes above): `historic_with_fallback`
0.780 / 0.030 / 0.669 / 0.808 / 0.559.

Per first-listed component (fewer than 5 labelled particles = "insufficient
data"); hit@1 / hit@3:

| Component | n | rule_engine | historic_with_fallback |
|---|---|---|---|
| CRI_INJECTOR_BODY | 118 | 0.068 / 0.212 | 0.653 / 0.890 |
| MAGNET_CORE | 57 | 0.895 / 0.912 | 0.877 / 0.930 |
| IC_STUD | 23 | 0.000 / 0.043 | 0.174 / 1.000 |
| NOZZLE_NEEDLE | 14 | 0.000 / 0.000 | 0.500 / 1.000 |
| NOZZLE_BODY | 13 | 0.000 / 0.000 | 0.923 / 0.923 |
| CRI_SEALING_RING | 13 | 0.769 / 0.923 | 0.923 / 1.000 |
| MAGNET_NUT | 11 | 0.000 / 0.000 | 0.909 / 0.909 |
| VALVE_BALL | 6 | 0.000 / 0.000 | 0.000 / 0.000 |
| ARMATURE_SPRING | 5 | 0.000 / 0.000 | 0.400 / 0.400 |
| VALVE_PISTON | 5 | 0.200 / 0.400 | 0.000 / 1.000 |
| ARMATURE_PLATE, ARMATURE_GUIDE, VFK_SHIM | 0 | insufficient data | insufficient data |

Valve Ball stays at 0: all 6 labelled particles are a silica / carbo-nitride
refractory (EXTERNAL) that the analyst attributed to the valve ball; the model
has no such class.

Per family (correct / labelled), rule_engine -> historic_with_fallback:
F1a 105/268 -> 237/268, F1b 60/89 -> 80/89, CRMN 0/26 -> 20/26,
F3 6/19 -> 19/19, F4 9/18 -> 13/18, F6a 7/13 -> 11/13, F8a 76/85 -> 77/85,
EXTERNAL 172/178 -> 163/178, F1c 3/7 -> 4/7, F8b 2/7 -> 0/7, F2 2/3 -> 3/3.

F8b (Zn-phosphate, 7 particles) got worse: 3 of them are pure Zn flakes the
model calls F8a, and without the rule-band prototype the Zn-Mn phosphate
flakes fall to F1a. The overall family gain (+0.047) outweighs this.

## Raw-report hold-out (never in a training fold)

| Engine | Family acc. (4 particles) |
|---|---|
| rule_engine | 1.00 |
| historic_model | 1.00 |
| combined | 1.00 |

The hold-out is 4 particles. Its only component label (DGV_BUSHING, n = 2) is
insufficient data. The hold-out is too small to rank the engines; the grouped
CV above is the basis of the decision.

## Live prediction path

`/api/analyze` (CRI) and `/api/crin/analyze` used to group an uploaded report
by EDS table page ("Particle #N"), so one analyst particle that spans several
pages was split and the headline used only one page. Uploaded Word reports are
now grouped by the analyst's particle sites (`services/eds/report_sites.py`,
the same parser as the training data), each particle is predicted separately,
and the particle with the most spectra is the headline (all particles are
listed under `particles`). The "Location of particle" header is used when the
extractor found no location. The JSON analyze endpoints now accept
`spectra_details`, so "Re-Predict All" no longer pools every particle.

End-to-end check on the raw reports through `run_prediction` (shipped full-data
model, so in-sample; only the difference between the rows is meaningful):

| CRI live path | Family | hit@1 | hit@3 |
|---|---|---|---|
| page grouping (before) | 0.914 | 0.809 | 0.901 |
| analyst-site grouping (now) | 0.914 | 0.819 | 0.908 |
## B.3 acceptance rule

An engine becomes the CRI default only if (a) hit@3 of each weak component is
above its grouped `rule_engine` baseline or is insufficient data, and (b)
overall family accuracy and hit@3 are not below the grouped baseline.

| Check | `historic_with_fallback` | `combined` |
|---|---|---|
| CRI_INJECTOR_BODY hit@3 above 0.212 | pass (0.890) | pass (0.424) |
| ARMATURE_PLATE / ARMATURE_GUIDE / VFK_SHIM | insufficient data (n = 0) | insufficient data |
| Family accuracy not below 0.620 | pass (0.879) | equal (0.620) |
| Overall hit@3 not below 0.434 | pass (0.875) | pass (0.566) |
| Accepted | **yes** | yes, but weaker |

The 95 % hit@3 figure came from leave-one-spectrum-out on the component
reference workbook and is not claimed on the complaint-grouped historic data.

## Decision recorded (task 5.5)

The user asked to "fix the CRI predictions like the CRIN" with the raw CRI
reports. With the full data the B.3 rule passes, so:

* The shipped CRI default engine is `historic_model`
  (`SHIPPED_ENGINE` in `services/rules/ruleset.py`). The particle model's
  answer is the headline when it is identified or ambiguous; when the model
  abstains the rule-engine result is the headline. This is the evaluated
  `historic_with_fallback` behaviour.
* The rule-engine result is still returned under `ruleEngine` in
  `/api/analyze`, and rule-engine candidates that the model did not rank are
  appended to `candidateComponents` with `share` 0, so the API contract keeps
  its fields.
* `rule_engine` and `combined` remain selectable in the rule settings.
* The preservation tests pin `{"engine": "rule_engine"}`, so the rule-engine
  behaviour is still checked against its snapshot (requirement 3.5 exemption
  for the default change).
* Components without labelled data (Armature Plate, Armature Guide, VFK Shim)
  are reported as "insufficient data".
