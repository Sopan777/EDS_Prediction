# Family names checked against the data workbooks

Checked on 2026-12-07.

## Applied on 2026-12-08

Text fixes only. Family ids, element bands, ratio gates, components and the trained models are unchanged.
A snapshot of 83 representative predictions (50 CRI, 33 CRIN) is identical before and after.

| Family | Field | Before | After |
|---|---|---|---|
| CRI F1b | grade hint | 16MnCr5-family / 1.5Mn steel | 1.5 Mn steel / ETG 100 resulphurised |
| CRIN-F1c | Knowledge Base name (and `family_class` of its 4 components) | Free-Cutting Steel (ETG 100) | 1.5 Mn Free-Cutting Steel (ETG 100) |
| CRIN-F7 | grade hint | 18CrNi8 / K12CrNi177K1 | SS 302/304 / SS316 / K12CrNi177K1; 18CrNi8 (Cr-Ni case-hardening) |

Correction to the CRIN-F7 row below: F7 is built for both groups. Its name is "Austenitic Stainless Steel /
Cr-Ni Steel" and its bands (Cr 1.5-22, Ni 1-14 wt%) cover the low-alloy 18CrNi8 of the Nozzle Body as well as
SS 302/304 and SS316. So Nozzle Body stays in F7, and the grade hint now names both groups.

Still open (each needs a decision before anything changes):
- "Sl48" (18CrNi8, Nozzle Body) is grouped as 1.5 Mn steel in the historic data (13 CRI sites, 1 CRIN site).
  Moving it changes the trained models.
- CRIN-F11 "Actuator & Specialized Fixtures": remove as a family, or give it a material name.
- The two CRIN name sets (Knowledge Base vs prediction): which one to keep.
- The component-list findings at the end of this file.

Sources:
- CRIN: `CRIN_Direct_Injector_EDAX_Extract.xlsx` (sheet Reports, column Chemistry; sheet Excel_Reference,
  ComponentName / Material Body) and `CRIN_Spectra_Consolidation.xlsx` (sheet Spectra, Material Body).
- CRI: `EDS_Internal_Report_Particle_Dataset(2).xlsx` (column chemistry). This workbook has no material body
  per component; component materials come from `rule_engine/knowledge/component_fingerprints.json`.
- How each analyst chemistry text was grouped into a family: `data/historic/crin_sites.csv` (570 sites) and
  `data/historic/cri_sites.csv` (1020 sites), which were built from these workbooks.

## Wrong or misleading (recommended fixes)

| Family | App text | Problem (evidence) | Suggested text |
|---|---|---|---|
| CRIN-F7 | grade hint "18CrNi8 / K12CrNi177K1" | 18CrNi8 (Excel: Nozzle Body "18CrNi8 (Sl48)") is a low-alloy Cr-Ni case-hardening steel, not austenitic stainless. Analysts write "SS 302/304", "SS316" for this family (12 sites). | grade hint "SS 302/304 / X12CrNi17-7 (K12CrNi177K1)"; Nozzle Body does not belong to this family |
| CRI F1b | grade hint "16MnCr5-family / 1.5Mn steel" | 16MnCr5 is a Cr-Mn case-hardening steel (CRI class CRMN, CRIN-F4), not a 1.5 Mn plain carbon steel. Analysts write "1.5 Mn Plain C steel" (46), "1.5 Mn steel", "ETG100". | grade hint "1.5 Mn steel / ETG 100 (resulphurised)" |
| CRI F1b, CRIN-F1c | analyst text "Sl48" grouped as 1.5 Mn steel | Excel says Sl48 = 18CrNi8 (Nozzle Body). 13 CRI sites and 1 CRIN site written "Sl48" are trained as 1.5 Mn steel. | regroup "Sl48" as a Cr-Ni low-alloy steel (needs a decision: no such family exists today) |
| CRIN-F11 | "Actuator & Specialized Fixtures" | Not a material family: it names component groups (Solenoid, Connector Pin, Dowel Pin), has no material body in Excel and no analyst chemistry. | decide: remove as a family, or name it by material once known |
| CRIN-F1c | "Free-Cutting Steel (ETG 100)" | Analysts call it "1.5 Mn Steel" (35 of 38 sites). The prediction text already says "Free-Cutting Mn Steel (ETG 100 / ~1.5 Mn)". | "1.5 Mn Free-Cutting Steel (ETG 100)" |

## Two names for the same CRIN family

Each CRIN family has a Knowledge Base name and a different name in predictions (`crin_engine/particle.py`,
CLASS_INFO). The Excel term analysts use is in the last column.

| Family | Knowledge Base | Prediction | Analysts (Excel) |
|---|---|---|---|
| CRIN-F1b | Plain Carbon Steel (Leaded / Free-Cutting) | Leaded Free-Cutting Steel | (C45 Pb, C45 PbK, 11SMnPb30 in Excel) |
| CRIN-F1c | Free-Cutting Steel (ETG 100) | Free-Cutting Mn Steel (ETG 100 / ~1.5 Mn) | 1.5 Mn Steel |
| CRIN-F2 | Low-Alloy Cr Bearing Steel | Cr Bearing Steel | 100Cr6, Ball bearing steel |
| CRIN-F3 | Tool & High-Speed Steel (HSS) | Tool / High-Speed Steel | Sl2b17 |
| CRIN-F4 | Cr-Mn Case-Hardening Steel | Cr-Mn Steel (case-hardening / structural) | Cr-Mn Steel (196 sites) |
| CRIN-F7 | Austenitic Stainless Steel / Cr-Ni Steel | Stainless / Cr-Ni Steel | SS 302/304, SS316 |
| CRIN-F8 | Copper & Copper-Tin Bronze | Copper / Cu-Sn Bronze | CuSn - Bronze, Brass |
| CRIN-F9 | Tin-Rich Alloy / Solder | Tin-base Alloy / Solder | Tin base |
| CRIN-F10 | Polymer / Fluoroelastomer / Non-Metallic | Non-metallic / Carbon-Organic | Non metallic, Carbon base non metallic |

## Matches the Excel data

CRIN-F1a Plain Carbon Steel (C45, C60, "Plain carbon steel"), CRIN-F2 (100Cr6 / Sl2 B1), CRIN-F3 (Sl2b17 (S6-5-2),
K40CrMoV51), CRIN-F4 (16MnCr5, 16MnCrS5), CRIN-F5 Cr-Mo Structural Steel (42 CrMo4, 42CrMoS4), CRIN-F6 Si-Cr Spring
Steel (VDSiCr DIN 17223), CRIN-F8 (CuSn8 R660, CuSn6), CRIN-F9, CRIN-F10 (FPM N28GW13).
CRI F1a (Plain C steel, Iron, Leaded plain C steel), F1c Si-Cr spring steel, F2, F3 (Sl2b17, Sl4b2, HSS M2),
F4 (SS 302/304), F6a (Cu-Sn), F8a (Zn flake / plating), F8b (ZnP flake), CRMN (Cr-Mn steel).
F5, F6b and F7 have no analyst chemistry in the workbook, so they could not be checked.

## Found on the way (component lists, not names)

- CRIN-F1a Plain Carbon Steel lists Injector Body (Excel: 42 CrMo4, a Cr-Mo steel) and Retaining Screw (C45 Pb, leaded).
- CRIN-F4 Cr-Mn Case-Hardening Steel lists Injector Body (42 CrMo4), Adjusting Disc (C45) and Setting Ring Gauge (42CrMoS4).
- Armature Plate: CRIN Excel says 16MnCrS5, the CRI fingerprint says Sl2 B1 / 100Cr6 (CRI F2).
- Excel material bodies "Polished" (Grub Screw, Magnet Core Coil) and "??" (Winding in Solenoid) are not materials.
- Analyst groups with no family of their own: cast iron (21 CRIN sites), refractory oxides (21), aluminium (4), iron base, W base, zinc, nickel plating.
- CRI F4 also holds SS 446 and SS 410/420/430 (ferritic / martensitic, not 18/8).
