# Rule validation — CRI

Generated 2026-12-01 23:14:48. 982 particles with spectra; 4 label/chemistry mismatches excluded from the counts; 4 rows flagged in total. Constants: {'MIN_SUPPORT': 3, 'MIN_SHARE': 0.05, 'MISMATCH_P': 0.8, 'folds': 5}.

## Families

| Family | Label | Support | Precision | Recall | Hit rate | Action | Suggested bands |
|---|---|---|---|---|---|---|---|
| F7 | Au-plated electrical contact | 0 | None | None | None | kept (no historic particles) | – |
| F6a | Cu-Sn bronze / Cu-Sn metal matrix composite | 12 | 0.769 | 0.833 | 0.25 | corrected (band) | Cr 0.0–2.545; Fe 0.0–47.255; Si 0.0–0.265; Sn 0.0–12.058 |
| F6b | Cu-Sn bronze layer on steel (bimetallic seal ring) | 0 | None | None | None | kept (no historic particles) | – |
| F5 | Ni-base alloy | 0 | 0.0 | None | None | kept (no historic particles) | – |
| F4 | Austenitic stainless steel 18/8 | 18 | 0.812 | 0.722 | 0.389 | corrected (band) | Cr 8.658–21.341; Fe 40.298–83.78; Mo 0.0–0.721; Ni 0.0–46.094; S 0.0–0.457 |
| F3 | Tool / high-speed steel | 19 | 0.613 | 1.0 | 0.421 | corrected (band); corrected (components) | Fe 76.191–92.304; Mn 0.0–0.631; Ni 0.0–0.508 |
| F8a | Zn-coated steel (galvanic / electroplated) | 85 | 0.905 | 0.894 | 0.576 | corrected (band); corrected (components) | Cr 0.0–1.23; Fe 0.0–49.117; Mn 0.0–0.578 |
| F8b | Zn-phosphate conversion coating on steel | 7 | 0.0 | 0.0 | 0.286 | corrected (band); corrected (components) | Al 0.0–0.974; Cr 0.0–1.036; Fe 0.0–94.021; Mn 0.0–3.481; S 0.0–0.15; Si 0.0–0.57; Zn 1.266–100.206 |
| F2 | Low-alloy Cr bearing steel | 3 | 0.094 | 1.0 | 1.0 | corrected (band) | Ni 0.0–0.3; Si 0.154–0.79 |
| F1c | Si-Cr spring steel | 7 | 0.571 | 0.571 | 0.429 | corrected (band); corrected (components) | Al 0.0–0.613; Cr 0.142–0.908; Mn 0.0–0.884 |
| F1b | ~1.5 Mn plain carbon steel | 88 | 0.436 | 0.898 | 0.761 | corrected (band); corrected (components) | Fe 92.612–99.63; S 0.0–0.15 |
| F1a | Plain / low-Mn carbon steel | 266 | 0.68 | 0.88 | 0.744 | corrected (band); corrected (components) | Fe 78.894–101.2 |

## Family × component

| Family | Component | In list | Support | Co-listing | First-listed | Hist. rank | Cur. rank | Spec-confirmed | Action |
|---|---|---|---|---|---|---|---|---|---|
| F7 | BLADE_TERMINAL | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F7 | MAGNET_COIL | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F6a | CRI_SEALING_RING | yes | 10.0 | 1.0 | 1.0 | 1 | 2 | yes | kept |
| F6a | BLADE_TERMINAL | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F6b | HP_SEALING | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F5 | CLAMPING_SADDLE | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F4 | BACK_FLOW_TUBE | yes | 1.0 | 0.333 | 0.333 | 2 | 1 | yes | kept |
| F4 | LOCKING_SLEEVE | yes | 0.0 | 0.0 | 0.0 | – | 2 | yes | kept |
| F4 | MAGNET_HOUSING | yes | 0.0 | 0.0 | 0.0 | – | 3 | yes | kept |
| F3 | NOZZLE_NEEDLE | no | 17.125 | 1.0 | 0.737 | 1 | – | no | added |
| F3 | VALVE_PISTON | yes | 13.125 | 0.947 | 0.263 | 2 | 1 | yes | kept |
| F8a | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F8a | NR_NUT | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F8b | CRI_INJECTOR_BODY | no | 3.0 | 1.0 | 1.0 | 1 | – | no | added |
| F8b | NR_NUT | yes | 1.339 | 1.0 | 0.0 | 2 | 2 | no | pruned -> low-prior tier |
| F8b | IC_STUD | yes | 1.25 | 0.667 | 0.0 | 3 | 1 | no | pruned -> low-prior tier |
| F2 | VALVE_PIECE | yes | 1.0 | 1.0 | 1.0 | 1 | 1 | yes | kept |
| F2 | ARMATURE_PLATE | yes | 0.625 | 1.0 | 0.0 | 2 | 2 | yes | kept |
| F2 | ARMATURE_GUIDE | yes | 0.455 | 1.0 | 0.0 | 3 | 3 | yes | kept |
| F2 | ARMATURE_BOLT | yes | 0.0 | 0.0 | 0.0 | – | 4 | yes | kept |
| F2 | BALL_GUIDE | yes | 0.0 | 0.0 | 0.0 | – | 5 | yes | kept |
| F2 | C_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 6 | yes | kept |
| F2 | PILLE | yes | 0.0 | 0.0 | 0.0 | – | 7 | yes | kept |
| F1c | ARMATURE_SPRING | yes | 4.0 | 1.0 | 1.0 | 1 | 1 | yes | kept |
| F1c | NOZZLE_SPRING | yes | 2.5 | 1.0 | 0.0 | 2 | 2 | yes | kept |
| F1c | VALVE_SPRING | yes | 0.909 | 0.5 | 0.0 | 3 | 3 | yes | kept |
| F1c | DFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 4 | no | pruned -> low-prior tier |
| F1c | UFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 5 | no | pruned -> low-prior tier |
| F1b | NOZZLE_BODY | no | 13.0 | 0.406 | 0.406 | 1 | – | no | added |
| F1b | MAGNET_NUT | no | 12.33 | 0.438 | 0.312 | 2 | – | no | added |
| F1b | NR_NUT | no | 6.205 | 0.281 | 0.062 | 3 | – | no | added |
| F1b | MAGNET_CORE | no | 4.0 | 0.125 | 0.125 | 4 | – | no | added |
| F1b | EDGE_FILTER | no | 3.08 | 0.125 | 0.062 | 5 | – | no | added |
| F1b | GUIDE_BUSH | yes | 0.0 | 0.0 | 0.0 | – | 1 | yes | kept |
| F1b | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 2 | no | pruned -> low-prior tier |
| F1a | CRI_INJECTOR_BODY | yes | 121.75 | 0.658 | 0.585 | 1 | 2 | yes | kept |
| F1a | IC_STUD | yes | 91.693 | 0.694 | 0.119 | 2 | 3 | yes | kept |
| F1a | MAGNET_CORE | yes | 54.071 | 0.29 | 0.275 | 3 | 1 | yes | kept |
| F1a | VSS | no | 19.773 | 0.218 | 0.0 | 4 | – | no | added |
| F1a | CRI_SHIM | yes | 1.0 | 0.005 | 0.005 | 10 | 5 | yes | kept |
| F1a | ARMATURE_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 4 | yes | kept |
| F1a | DFK_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 6 | yes | kept |
| F1a | DFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 7 | yes | kept |
| F1a | DOWEL_PIN | yes | 0.0 | 0.0 | 0.0 | – | 8 | yes | kept |
| F1a | M_M_HPP_COMPONENT | yes | 0.0 | 0.0 | 0.0 | – | 9 | yes | kept |
| F1a | RLS_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 10 | yes | kept |
| F1a | SEALING_RING | yes | 0.0 | 0.0 | 0.0 | – | 11 | yes | kept |
| F1a | SUPPORT_SEALING | yes | 0.0 | 0.0 | 0.0 | – | 12 | yes | kept |
| F1a | UFK_SPRING | yes | 0.0 | 0.0 | 0.0 | – | 13 | yes | kept |
| F1a | VALVE_NUT | yes | 0.0 | 0.0 | 0.0 | – | 15 | yes | kept |
| F1a | VFK_SHIM | yes | 0.0 | 0.0 | 0.0 | – | 14 | yes | kept |

## Flagged label / chemistry mismatches (excluded from pruning evidence)

- `CRI.I.25-192|0Km CRI.I. 25-192 Particle In Z Hole (M&M) ……24.fromdoc|1` (CRI.I.25-192): analyst component **NR_NUT** (documented F8a) but measured F1b (p=0.928)
- `CRI.I.24-22|0Km CRI.I. 24-22 Particle in Body (SMLI) ....22.fromdoc|1` (CRI.I.24-22): analyst component **CRI_INJECTOR_BODY** (documented F1a) but measured F8b (p=0.95)
- `CRI.I.24-22|0Km CRI.I. 24-22 Particle in Body (SMLI) ....22.fromdoc|2` (CRI.I.24-22): analyst component **CRI_INJECTOR_BODY** (documented F1a) but measured F8b (p=0.95)
- `CRI.I.26-143|Field CRI.I. 26-143 Particle In Bar Filter (M&M) .....15.fro|1` (CRI.I.26-143): analyst component **CRI_SHIM** (documented F1a) but measured F6a (p=0.95)
