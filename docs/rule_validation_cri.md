# Rule validation — CRI

Generated 2026-11-20 15:27:42. 338 particles with spectra; 1 label/chemistry mismatches excluded from the counts; 1 rows flagged in total. Constants: {'MIN_SUPPORT': 3, 'MIN_SHARE': 0.05, 'MISMATCH_P': 0.8, 'folds': 5}.

## Families

| Family | Label | Support | Precision | Recall | Hit rate | Action | Suggested bands |
|---|---|---|---|---|---|---|---|
| F7 | Au-plated electrical contact | 0 | 0.0 | None | None | kept (no historic particles) | – |
| F6a | Cu-Sn bronze / Cu-Sn metal matrix composite | 1 | 0.333 | 1.0 | 0.0 | kept | – |
| F6b | Cu-Sn bronze layer on steel (bimetallic seal ring) | 0 | None | None | None | kept (no historic particles) | – |
| F5 | Ni-base alloy | 0 | None | None | None | kept (no historic particles) | – |
| F4 | Austenitic stainless steel 18/8 | 0 | 0.0 | None | None | kept (no historic particles) | – |
| F3 | Tool / high-speed steel | 0 | 0.0 | None | None | kept (no historic particles) | – |
| F8a | Zn-coated steel (galvanic / electroplated) | 26 | 0.885 | 0.885 | 0.577 | corrected (band); corrected (components) | Cr 0.0–0.15; Fe 0.0–46.005; Mn 0.0–0.15 |
| F8b | Zn-phosphate conversion coating on steel | 0 | 0.0 | None | None | kept (no historic particles) | – |
| F2 | Low-alloy Cr bearing steel | 3 | 0.094 | 1.0 | 1.0 | corrected (band) | Ni 0.0–0.3 |
| F1c | Si-Cr spring steel | 1 | 0.5 | 1.0 | 1.0 | corrected (components) | – |
| F1b | ~1.5 Mn plain carbon steel | 22 | 0.375 | 0.818 | 0.818 | corrected (band); corrected (components) | S 0.0–0.15 |
| F1a | Plain / low-Mn carbon steel | 87 | 0.717 | 0.759 | 0.805 | corrected (order) | – |

## Family × component

| Family | Component | In list | Support | Co-listing | First-listed | Hist. rank | Cur. rank | Spec-confirmed | Action |
|---|---|---|---|---|---|---|---|---|---|
| F7 | BLADE_TERMINAL | yes | 0.0 | 0.0 | 0.0 | – | 1 | no | pruned -> low-prior tier |
| F7 | MAGNET_COIL | yes | 0.0 | 0.0 | 0.0 | – | 2 | yes | kept |
| F6a | BLADE_TERMINAL | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F6a | CRI_SEALING_RING | yes | 0.0 | 0.0 | 0.0 | – | 2 | yes | kept |
| F6b | HP_SEALING | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F5 | CLAMPING_SADDLE | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F4 | BACK_FLOW_TUBE | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F4 | LOCKING_SLEEVE | yes | 0.0 | 0.0 | 0.0 | – | 2 | yes | kept |
| F4 | MAGNET_HOUSING | yes | 0.0 | 0.0 | 0.0 | – | 3 | yes | kept |
| F3 | VALVE_PISTON | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F8a | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 1 | no | pruned -> low-prior tier |
| F8a | NR_NUT | yes | 0.0 | 0.0 | 0.0 | – | 2 | yes | kept |
| F8b | IC_STUD | yes | 0.0 | 0.0 | 0.0 | – | 1 | no | pruned -> low-prior tier |
| F8b | NR_NUT | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F2 | VALVE_PIECE | yes | 1.0 | 0.5 | 0.5 | 2 | 7 | yes | kept |
| F2 | ARMATURE_PLATE | yes | 0.625 | 0.5 | 0.0 | 4 | 3 | yes | kept |
| F2 | ARMATURE_GUIDE | yes | 0.455 | 0.5 | 0.0 | 5 | 2 | yes | kept |
| F2 | ARMATURE_BOLT | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F2 | BALL_GUIDE | yes | 0.0 | 0.0 | 0.0 | – | 4 | yes | kept |
| F2 | C_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 5 | yes | kept |
| F2 | PILLE | yes | 0.0 | 0.0 | 0.0 | – | 6 | yes | kept |
| F1c | ARMATURE_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F1c | DFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F1c | NOZZLE_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 3 | yes | kept |
| F1c | UFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 4 | no | pruned -> low-prior tier |
| F1c | VALVE_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 5 | yes | kept |
| F1b | GUIDE_BUSH | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F1b | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F1a | MAGNET_CORE | yes | 45.0 | 0.804 | 0.804 | 1 | 9 | yes | kept |
| F1a | CRI_INJECTOR_BODY | yes | 10.0 | 0.179 | 0.179 | 2 | 2 | yes | kept |
| F1a | IC_STUD | yes | 6.625 | 0.179 | 0.018 | 3 | 7 | yes | kept |
| F1a | ARMATURE_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F1a | CRI_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 3 | yes | kept |
| F1a | DFK_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 4 | yes | kept |
| F1a | DFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 5 | yes | kept |
| F1a | DOWEL_PIN | yes | 0.0 | 0.0 | 0.0 | – | 6 | yes | kept |
| F1a | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 8 | yes | kept |
| F1a | RLS_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 10 | yes | kept |
| F1a | SEALING_RING | yes | 0.0 | 0.0 | 0.0 | – | 11 | yes | kept |
| F1a | SUPPORT_SEALING | yes | 0.0 | 0.0 | 0.0 | – | 12 | yes | kept |
| F1a | UFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 13 | yes | kept |
| F1a | VALVE_NUT | yes | 0.0 | 0.0 | 0.0 | – | 15 | yes | kept |
| F1a | VFK_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 14 | yes | kept |

## Flagged label / chemistry mismatches (excluded from pruning evidence)

- `CRI.I.26-16|0Km CRI.I. 26-16 Particle In IC Stud (M&M) ....28.doc|1` (CRI.I.26-16): analyst component **NR_NUT** (documented F8a) but measured F1b (p=0.847)
