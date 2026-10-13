"""
training/build_crin_material_families.py
========================================
Creates crin_engine/knowledge/material_families.json and updates
crin_engine/knowledge/injector_components.json so each of the 49 components
(including all 48 from EDS Consolidation CRIN.xlsx) is explicitly associated
with its metallurgical material family ID (CRIN-F1a through CRIN-F11).
"""

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = PROJECT_ROOT / "crin_engine" / "knowledge"

# Define the 13 Material Families for CRIN
MATERIAL_FAMILIES = {
    "CRIN-F1a": {
        "family_id": "CRIN-F1a",
        "label": "Plain Carbon Steel",
        "grade_hint": "C45 / C60",
        "discriminators": ["Fe"],
        "note": "Unalloyed / carbon steel; low alloy content, Mn typically < 0.9 wt% on metal basis.",
        "components": [
            "ADJUSTING_DISC",
            "ARMATURE_WASHER",
            "LIFT_SETTING_RING_GAUGE",
            "PISTON_WASHER",
            "SUPPORT_RING",
            "IC_STUD",
        ],
        "element_bands": {
            "Fe": {"min": 95.0, "max": 99.8, "mean": 98.0, "required": True},
            "Mn": {"min": 0.2, "max": 1.0, "mean": 0.65, "required": False},
            "Si": {"min": 0.0, "max": 0.8, "mean": 0.30, "required": False},
            "Al": {"min": 0.0, "max": 0.8, "mean": 0.40, "required": False},
            "Cr": {"min": 0.0, "max": 0.45, "mean": 0.15, "required": False},
        },
        "foreign_elements": ["W", "Mo", "Ni", "Cu", "Sn", "Zn", "Au"],
    },
    "CRIN-F1b": {
        "family_id": "CRIN-F1b",
        "label": "Plain Carbon Steel (Leaded / Free-Cutting)",
        "grade_hint": "C45 Pb / C45 PbK / 11SMnPb30",
        "discriminators": ["Mn", "Pb", "S"],
        "note": "Leaded free-machining carbon steel; distinct Pb or S additions with Mn 0.4-1.8 wt%.",
        "components": [
            "RETAINING_SCREW",
            "NOZZLE_NUT",
            "EDGE_FILTER",
        ],
        "element_bands": {
            "Fe": {"min": 88.0, "max": 98.5, "mean": 94.0, "required": True},
            "Mn": {"min": 0.4, "max": 2.2, "mean": 1.25, "required": True},
            "Pb": {"min": 0.05, "max": 2.5, "mean": 0.35, "required": True},
            "S": {"min": 0.0, "max": 1.5, "mean": 0.30, "required": False},
            "Si": {"min": 0.0, "max": 0.8, "mean": 0.40, "required": False},
            "Cr": {"min": 0.0, "max": 0.45, "mean": 0.15, "required": False},
        },
        "foreign_elements": ["W", "Mo", "Ni", "Sn", "Zn", "Au"],
    },
    "CRIN-F1c": {
        "family_id": "CRIN-F1c",
        "label": "Free-Cutting Steel (ETG 100)",
        "grade_hint": "ETG 100 / Resulphurised Steel",
        "discriminators": ["Mn", "P", "S"],
        "note": "High-strength free-cutting steel (ETG 100) with elevated Mn (1.0-2.2 wt%) and sulfur/phosphorus.",
        "components": [
            "DGV_BUSHING",
            "MAGNET_NUT",
            "CAP_NUT",
            "GRUB_SCREW",
        ],
        "element_bands": {
            "Fe": {"min": 94.0, "max": 99.2, "mean": 97.2, "required": True},
            "Mn": {"min": 0.8, "max": 2.8, "mean": 1.35, "required": True},
            "P": {"min": 0.0, "max": 2.0, "mean": 0.15, "required": False},
            "S": {"min": 0.0, "max": 1.5, "mean": 0.25, "required": False},
            "Cr": {"min": 0.0, "max": 0.45, "mean": 0.15, "required": False},
        },
        "foreign_elements": ["W", "Mo", "Ni", "Sn", "Au"],
    },
    "CRIN-F2": {
        "family_id": "CRIN-F2",
        "label": "Low-Alloy Cr Bearing Steel",
        "grade_hint": "100Cr6 / Sl2 B1",
        "discriminators": ["Cr"],
        "note": "Standard bearing steel 100Cr6 (Sl2 B1); Cr 1.0-2.8 wt% on metal basis, Fe ~96 wt%, low Mn (< 0.6 wt%).",
        "components": [
            "VALVE_PIECE",
            "VALVE_BALL",
            "BALL_GUIDANCE",
            "INTERMEDIATE_PIN",
            "ARMATURE_BOLT",
            "SEAL_BALL",
            "BALL_MAGNET",
        ],
        "element_bands": {
            "Fe": {"min": 93.0, "max": 99.0, "mean": 96.5, "required": True},
            "Cr": {"min": 0.9, "max": 3.2, "mean": 1.65, "required": True},
            "Mn": {"min": 0.1, "max": 0.65, "mean": 0.38, "required": False},
            "Si": {"min": 0.0, "max": 0.6, "mean": 0.28, "required": False},
        },
        "foreign_elements": ["W", "Mo", "Cu", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F3": {
        "family_id": "CRIN-F3",
        "label": "Tool & High-Speed Steel (HSS)",
        "grade_hint": "Sl2b17 (S6-5-2) / K40CrMoV51",
        "discriminators": ["W", "Mo", "V", "Cr"],
        "note": "M2 high speed steel (Sl2b17 / S6-5-2) heavily alloyed with W (6-12%), Mo (4-8%), V (1.5-3.5%), Cr (3.5-5.5%).",
        "components": [
            "NOZZLE_NEEDLE",
            "VALVE_PISTON",
            "PISTON_ROD",
            "DOWEL_PIN",
        ],
        "element_bands": {
            "Fe": {"min": 65.0, "max": 85.0, "mean": 75.0, "required": True},
            "W": {"min": 4.0, "max": 14.0, "mean": 8.5, "required": True},
            "Mo": {"min": 3.0, "max": 9.0, "mean": 5.8, "required": True},
            "V": {"min": 1.0, "max": 4.0, "mean": 2.4, "required": True},
            "Cr": {"min": 2.5, "max": 6.0, "mean": 4.2, "required": True},
        },
        "ratios": [
            {"num": "W", "den": "Mo", "min": 0.9, "max": 2.2, "note": "W/Mo ratio ~1.4 in S6-5-2 HSS"}
        ],
        "foreign_elements": ["Cu", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F4": {
        "family_id": "CRIN-F4",
        "label": "Cr-Mn Case-Hardening Steel",
        "grade_hint": "16MnCr5 / 16MnCrS5",
        "discriminators": ["Cr", "Mn", "Si"],
        "note": "Case-hardening Cr-Mn steel (16MnCr5 / 16MnCrS5); Cr 0.7-1.8 wt%, Mn 0.8-1.8 wt%, Si <= 1.15 wt%.",
        "components": [
            "MAGNET_CORE",
            "MAGNET_SLEEVE",
            "MAGNET_HOUSING",
            "ARMATURE_PLATE",
        ],
        "element_bands": {
            "Fe": {"min": 93.5, "max": 98.5, "mean": 96.2, "required": True},
            "Cr": {"min": 0.6, "max": 2.2, "mean": 1.15, "required": True},
            "Mn": {"min": 0.65, "max": 2.2, "mean": 1.25, "required": True},
            "Si": {"min": 0.0, "max": 1.15, "mean": 0.35, "required": False},
        },
        "foreign_elements": ["W", "Cu", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F5": {
        "family_id": "CRIN-F5",
        "label": "Cr-Mo Structural Steel",
        "grade_hint": "42CrMo4 / 50CrMo4 / 42CrMoS4",
        "discriminators": ["Cr", "Mo"],
        "note": "Cr-Mo structural steel (42CrMo4 / 50CrMo4); Cr 0.8-1.8 wt%, Mo 0.15-0.5 wt%, Mn 0.5-1.0 wt%.",
        "components": [
            "INJECTOR_BODY",
            "HIGH_PRESSURE_CONNECTOR",
            "SETTING_RING_GAUGE",
        ],
        "element_bands": {
            "Fe": {"min": 93.0, "max": 98.8, "mean": 96.5, "required": True},
            "Cr": {"min": 0.8, "max": 2.0, "mean": 1.25, "required": True},
            "Mn": {"min": 0.4, "max": 1.2, "mean": 0.78, "required": True},
            "Mo": {"min": 0.0, "max": 0.8, "mean": 0.25, "required": False},
            "Si": {"min": 0.0, "max": 0.8, "mean": 0.35, "required": False},
        },
        "foreign_elements": ["W", "Ni", "Cu", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F6": {
        "family_id": "CRIN-F6",
        "label": "Si-Cr Spring Steel",
        "grade_hint": "VDSiCr / DIN 17223",
        "discriminators": ["Si", "Cr"],
        "note": "High-strength Si-Cr valve spring steel (VDSiCr / DIN 17223); Si 1.15-3.2 wt%, Cr 0.4-1.4 wt%.",
        "components": [
            "ARMATURE_SPRING",
            "NOZZLE_SPRING",
            "VALVE_SPRING",
            "VFK_SPRING_SMALL",
        ],
        "element_bands": {
            "Fe": {"min": 89.0, "max": 97.5, "mean": 94.0, "required": True},
            "Si": {"min": 1.15, "max": 3.2, "mean": 1.80, "required": True},
            "Cr": {"min": 0.4, "max": 1.4, "mean": 0.72, "required": True},
            "Mn": {"min": 0.3, "max": 1.1, "mean": 0.70, "required": False},
        },
        "foreign_elements": ["W", "Mo", "Ni", "Cu", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F7": {
        "family_id": "CRIN-F7",
        "label": "Austenitic Stainless Steel / Cr-Ni Steel",
        "grade_hint": "18CrNi8 / K12CrNi177K1",
        "discriminators": ["Cr", "Ni"],
        "note": "High-alloy Cr-Ni case hardening or stainless steel (18CrNi8 / 12CrNi17-7); Cr and Ni both present.",
        "components": [
            "NOZZLE_BODY",
            "OVERLIFT_SETTING_RING_GAUGE",
        ],
        "element_bands": {
            "Fe": {"min": 65.0, "max": 95.0, "mean": 91.0, "required": True},
            "Cr": {"min": 1.5, "max": 22.0, "mean": 2.5, "required": True},
            "Ni": {"min": 1.0, "max": 14.0, "mean": 2.0, "required": True},
            "Mn": {"min": 0.0, "max": 2.0, "mean": 0.6, "required": False},
        },
        "foreign_elements": ["W", "Sn", "Zn", "Au", "Pb"],
    },
    "CRIN-F8": {
        "family_id": "CRIN-F8",
        "label": "Copper & Copper-Tin Bronze",
        "grade_hint": "CuSn6 / CuSn8 R660 / Pure Cu",
        "discriminators": ["Cu", "Sn"],
        "note": "Copper base alloys, solenoid copper windings, and bronze sealing rings (CuSn6 / CuSn8).",
        "components": [
            "SEALING_RING",
            "TERMINAL",
            "MAGNET_CORE_COIL",
            "WINDING_IN_SOLENOID",
        ],
        "element_bands": {
            "Cu": {"min": 12.0, "max": 100.0, "mean": 80.0, "required": True},
            "Sn": {"min": 0.0, "max": 20.0, "mean": 3.5, "required": False},
        },
        "foreign_elements": ["W", "Mo", "V"],
    },
    "CRIN-F9": {
        "family_id": "CRIN-F9",
        "label": "Tin-Rich Alloy / Solder",
        "grade_hint": "Sn-Cu Solder / Terminal Clip",
        "discriminators": ["Sn", "Cu"],
        "note": "Tin-dominated terminal clips and solder connectors (Sn > 80 wt%, Cu 1-8 wt%).",
        "components": [
            "MAGNET_COIL_CONNECTOR",
            "MAGNET_TERMINAL_LOCKING_CLIP",
        ],
        "element_bands": {
            "Sn": {"min": 75.0, "max": 99.0, "mean": 92.0, "required": True},
            "Cu": {"min": 0.5, "max": 10.0, "mean": 3.0, "required": False},
        },
        "foreign_elements": ["W", "Mo", "V", "Ni"],
    },
    "CRIN-F10": {
        "family_id": "CRIN-F10",
        "label": "Polymer / Fluoroelastomer / Non-Metallic",
        "grade_hint": "FPM (Viton) / PTFE / Engineering Plastic",
        "discriminators": ["C", "O", "F"],
        "note": "Elastomeric O-rings, PTFE composite seals, and plastic magnet housing components (C+O > 60%, low metal signal).",
        "components": [
            "O_RING",
            "PIN_O_RING",
            "MAGNET_GROUP_PLASTIC",
        ],
        "element_bands": {},
        "foreign_elements": [],
    },
    "CRIN-F11": {
        "family_id": "CRIN-F11",
        "label": "Actuator & Specialized Fixtures",
        "grade_hint": "Solenoid Actuator / Connector / Tooling Pin",
        "discriminators": [],
        "note": "Compound electro-mechanical assemblies and specialty tooling fixtures.",
        "components": [
            "SOLENOID",
            "CONNECTOR_PIN",
            "DOWEL_PIN_EDS",
        ],
        "element_bands": {},
        "foreign_elements": [],
    },
}

def main():
    print("=" * 65)
    print("Building CRIN Material Families & Updating Components...")
    print("=" * 65)

    # 1. Save crin_engine/knowledge/material_families.json
    fam_json_path = KNOWLEDGE_DIR / "material_families.json"
    with open(fam_json_path, "w", encoding="utf-8") as f:
        json.dump({
            "version": "2.0.0",
            "target": "material family -> grade hint -> ranked candidate components",
            "description": "Metallurgical Material Families for CRIN Direct Injectors, covering all 48 components.",
            "families": MATERIAL_FAMILIES
        }, f, indent=2, ensure_ascii=False)
    print(f"[OK] Written: {fam_json_path}")
    print(f"  {len(MATERIAL_FAMILIES)} Material Families registered.")

    # 2. Update injector_components.json with family_id
    comp_json_path = KNOWLEDGE_DIR / "injector_components.json"
    with open(comp_json_path, "r", encoding="utf-8") as f:
        kb_data = json.load(f)

    comps = kb_data.get("components", {})
    
    # Map component -> family_id
    comp_to_family = {}
    for fid, fdef in MATERIAL_FAMILIES.items():
        for cid in fdef["components"]:
            comp_to_family[cid] = (fid, fdef["label"], fdef["grade_hint"])

    updated_count = 0
    for cid, cdata in comps.items():
        if cid in comp_to_family:
            fid, flabel, fgrade = comp_to_family[cid]
            cdata["family_id"] = fid
            cdata["family_class"] = flabel
            if cdata.get("material_grade") in ("Unknown", "", "0", None):
                cdata["material_grade"] = fgrade
            updated_count += 1
        else:
            print(f"  WARNING: Component {cid} has no family mapped!")

    with open(comp_json_path, "w", encoding="utf-8") as f:
        json.dump(kb_data, f, indent=2, ensure_ascii=False)
    print(f"[OK] Updated: {comp_json_path}")
    print(f"  {updated_count} components mapped to families.")

    # Check coverage of all 48 File 1 components
    print("\nVerifying Family Membership Distribution:")
    for fid, fdef in sorted(MATERIAL_FAMILIES.items()):
        cmps = fdef["components"]
        print(f"  {fid:<10} | {fdef['label']:<42} | {len(cmps)} components")

if __name__ == "__main__":
    main()
