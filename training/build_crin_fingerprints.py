"""
training/build_crin_fingerprints.py
===================================
Builds statistical component fingerprints and rule knowledge bases for CRIN
(Customer Rejection Investigation and Notification) direct injector components.
"""

import json
import os
from pathlib import Path
import pandas as pd
import numpy as np

# Path configuration
EXCEL_PATH = Path(r"C:\Users\sopan\.gemini\antigravity\brain\0069441d-bab5-400d-9730-29517e0cb8e1\.user_uploaded\media_1791783597737.xlsx")
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "crin_engine" / "knowledge"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

NON_ALLOY_ELEMENTS = {"C", "O", "N", "F", "Ca", "K", "Na", "Cl", "Mg", "Br", "Rb", "Ta"}
ALLOY_ELEMENTS = ["Fe", "Cr", "Mn", "Ni", "Mo", "Cu", "Sn", "Zn", "Si", "Al", "V", "W", "P", "S", "Ti"]

# Metadata mapping based on metallurgical documentation in CRIN data
COMPONENT_METADATA = {
    "Magnet Sleeve": {
        "id": "MAGNET_SLEEVE",
        "display_name": "Magnet Sleeve",
        "material_body": "16MnCrS5",
        "material_grade": "16MnCrS5",
        "family_class": "Cr-Mn Steel",
        "discriminator_elements": ["Cr", "Mn", "Mo", "S"],
        "critical_notes": "Metallurgically identical to Armature Plate (16MnCrS5). Distinguish via particle location (e.g. NB Seat vs Z Hole)."
    },
    "Magnet Core": {
        "id": "MAGNET_CORE",
        "display_name": "Magnet Core",
        "material_body": "F00RJ00571, 16MnCr5",
        "material_grade": "16MnCr5",
        "family_class": "Cr-Mn Steel",
        "discriminator_elements": ["Cr", "Mn", "Fe"],
        "critical_notes": "Core magnetic circuit pole piece."
    },
    "DGV bushing": {
        "id": "DGV_BUSHING",
        "display_name": "DGV Bushing",
        "material_body": "ETG 100",
        "material_grade": "ETG 100",
        "family_class": "Mn Steel",
        "discriminator_elements": ["Mn", "Fe"],
        "critical_notes": "High manganese free-cutting steel (ETG 100). Distinct Mn > 1.2%."
    },
    "Valve piece": {
        "id": "VALVE_PIECE",
        "display_name": "Valve Piece",
        "material_body": "Sl2 B1 / 100Cr6",
        "material_grade": "100Cr6",
        "family_class": "Bearing Steel",
        "discriminator_elements": ["Cr", "Fe"],
        "critical_notes": "High carbon chromium bearing steel. Distinct Cr 1.3-1.6% with low Mn."
    },
    "Nozzle Needle": {
        "id": "NOZZLE_NEEDLE",
        "display_name": "Nozzle Needle",
        "material_body": "Sl2b17 (S6-5-2)",
        "material_grade": "S6-5-2 (M2 HSS)",
        "family_class": "High Speed Steel",
        "discriminator_elements": ["W", "Mo", "V", "Cr"],
        "critical_notes": "Tungsten-Molybdenum HSS. Distinct W > 3.0%, Mo > 3.0%, V > 1.0%."
    },
    "Injector Body": {
        "id": "INJECTOR_BODY",
        "display_name": "Injector Body",
        "material_body": "42 CrMo4 (VS18696 SL)",
        "material_grade": "42CrMo4",
        "family_class": "Cr-Mo Steel",
        "discriminator_elements": ["Cr", "Mo", "Mn"],
        "critical_notes": "Quenched and tempered alloy steel."
    },
    "Retaining screw": {
        "id": "RETAINING_SCREW",
        "display_name": "Retaining Screw",
        "material_body": "C45 Pb",
        "material_grade": "C45Pb",
        "family_class": "Plain Carbon Steel",
        "discriminator_elements": ["Fe", "Mn"],
        "critical_notes": "Lead-alloyed medium carbon steel."
    },
    "Armature plate": {
        "id": "ARMATURE_PLATE",
        "display_name": "Armature Plate",
        "material_body": "16MnCrS5",
        "material_grade": "16MnCrS5",
        "family_class": "Cr-Mn Steel",
        "discriminator_elements": ["Cr", "Mn", "S"],
        "critical_notes": "Shares 16MnCrS5 grade with Magnet Sleeve."
    },
    "Adjusting Disc": {
        "id": "ADJUSTING_DISC",
        "display_name": "Adjusting Disc",
        "material_body": "C45",
        "material_grade": "C45",
        "family_class": "Plain Carbon Steel",
        "discriminator_elements": ["Fe", "Mn"],
        "critical_notes": "Medium carbon steel adjusting shim."
    },
    "nozzle spring": {
        "id": "NOZZLE_SPRING",
        "display_name": "Nozzle Spring",
        "material_body": "VDSiCr DIN 17223",
        "material_grade": "VDSiCr",
        "family_class": "Spring Steel",
        "discriminator_elements": ["Si", "Cr", "Fe"],
        "critical_notes": "Silicon-Chromium valve spring steel."
    },
    "IC stud": {
        "id": "IC_STUD",
        "display_name": "IC Stud",
        "material_body": "Low-alloy carbon steel",
        "material_grade": "C-Steel",
        "family_class": "Plain Carbon Steel",
        "discriminator_elements": ["Fe", "Mn"],
        "critical_notes": "Inlet connector stud."
    },
    "O Ring": {
        "id": "O_RING",
        "display_name": "O-Ring",
        "material_body": "FPM (N28GW13)",
        "material_grade": "Fluorocarbon Rubber (FPM)",
        "family_class": "Polymer / Rubber",
        "discriminator_elements": ["C", "O", "F"],
        "critical_notes": "Non-metallic fluorocarbon elastomer seal."
    }
}

def main():
    print(f"Reading {EXCEL_PATH}...")
    df = pd.read_excel(EXCEL_PATH, sheet_name="Spectra")
    
    # Filter in stats
    df_valid = df[df["In stats"] == "Yes"].copy()
    print(f"Total rows: {len(df)}, Usable In-Stats rows: {len(df_valid)}")

    # Clean element columns: replace NaNs with 0.0, clamp negatives to 0.0
    for col in ALLOY_ELEMENTS:
        if col in df_valid.columns:
            df_valid[col] = df_valid[col].fillna(0.0).apply(lambda x: max(0.0, float(x)))
        else:
            df_valid[col] = 0.0

    components_out = {}
    aliases_out = {"aliases": {}, "canonical": {}}

    for raw_name, meta in COMPONENT_METADATA.items():
        cid = meta["id"]
        # Match rows
        c_rows = df_valid[df_valid["ComponentName"].str.strip().str.lower() == raw_name.strip().lower()]
        count = len(c_rows)
        quality = "HIGH" if count >= 20 else ("MEDIUM" if count >= 8 else "LOW")
        
        print(f"Processing {cid} ({raw_name}): {count} spectra ({quality})")
        
        # Calculate metal-basis normalized composition
        elem_stats = {}
        if count > 0:
            # Calculate sum of alloy elements per row
            alloy_sums = c_rows[ALLOY_ELEMENTS].sum(axis=1)
            # Avoid division by zero
            alloy_sums = alloy_sums.replace(0, 1.0)
            
            norm_matrix = c_rows[ALLOY_ELEMENTS].div(alloy_sums, axis=0) * 100.0

            for el in ALLOY_ELEMENTS:
                series = norm_matrix[el]
                active_series = series[series > 0.01]
                freq = float(len(active_series) / count)
                
                if freq > 0.80:
                    role = "expected"
                elif freq >= 0.20:
                    role = "common"
                else:
                    role = "rare"

                median_val = float(series.median())
                q1_val = float(series.quantile(0.25))
                q3_val = float(series.quantile(0.75))
                iqr_val = float(q3_val - q1_val)
                mean_val = float(series.mean())
                std_val = float(series.std()) if count > 1 else 0.0
                min_val = float(series.min())
                max_val = float(series.max())

                elem_stats[el] = {
                    "element": el,
                    "median": round(median_val, 3),
                    "q1": round(q1_val, 3),
                    "q3": round(q3_val, 3),
                    "iqr": round(iqr_val, 3),
                    "mean": round(mean_val, 3),
                    "std": round(std_val, 3),
                    "min": round(min_val, 3),
                    "max": round(max_val, 3),
                    "sample_count": int(len(active_series)),
                    "frequency": round(freq, 3),
                    "role": role
                }
        else:
            # Fallback stats
            for el in ALLOY_ELEMENTS:
                elem_stats[el] = {
                    "element": el,
                    "median": 0.0, "q1": 0.0, "q3": 0.0, "iqr": 0.0,
                    "mean": 0.0, "std": 0.0, "min": 0.0, "max": 0.0,
                    "sample_count": 0, "frequency": 0.0, "role": "rare"
                }

        components_out[cid] = {
            "component_id": cid,
            "display_name": meta["display_name"],
            "raw_name": raw_name,
            "material_body": meta["material_body"],
            "material_grade": meta["material_grade"],
            "family_class": meta["family_class"],
            "sample_count": count,
            "fingerprint_quality": quality,
            "discriminator_elements": meta["discriminator_elements"],
            "critical_notes": meta["critical_notes"],
            "elements": elem_stats
        }

        # Aliases
        aliases_out["canonical"][cid] = {
            "display_name": meta["display_name"],
            "material_grade": meta["material_grade"],
            "family_class": meta["family_class"]
        }
        for alias_candidate in [raw_name, raw_name.lower(), raw_name.upper(), meta["display_name"], cid]:
            aliases_out["aliases"][alias_candidate] = cid

    # Write injector_components.json
    kb_payload = {
        "version": "1.0.0",
        "scope": "CRIN Direct Injector Component Knowledge Base",
        "source": "CRIN_Direct_Injector_EDAX_Extract.xlsx",
        "total_in_stats_spectra": len(df_valid),
        "components": components_out
    }

    comp_path = OUTPUT_DIR / "injector_components.json"
    with open(comp_path, "w", encoding="utf-8") as f:
        json.dump(kb_payload, f, indent=2)
    print(f"Wrote {comp_path}")

    alias_path = OUTPUT_DIR / "component_aliases.json"
    with open(alias_path, "w", encoding="utf-8") as f:
        json.dump(aliases_out, f, indent=2)
    print(f"Wrote {alias_path}")

    # Build NaP stations knowledge base from File 2 Reports sheet
    nap_stations_payload = {
        "version": "1.0.0",
        "scope": "CRIN Indirect Material Source — NaP Production Stations and Fixtures",
        "stations": [
            {
                "station_id": "STATION_111",
                "station_name": "Station 111 — CRIn Electric AH Checking",
                "process": "Electric AH Checking & Pneumatic Tightness Checking",
                "fixtures": ["Electric AH Contact Probe", "Pneumatic Clamp Socket"],
                "material": "SS 304 / Hardened Steel"
            },
            {
                "station_id": "STATION_10",
                "station_name": "Station 10 — CRIn Inlet Connector Assembly",
                "process": "Inlet Connector Pressing & Torque Tightening",
                "fixtures": ["Inlet Connector Assembly Guide", "Tightening Spanner Socket"],
                "material": "Tool Steel / Cr-V Steel"
            },
            {
                "station_id": "STATION_20_1",
                "station_name": "Station 20.1 / 10.1 — Holding Fixture",
                "process": "Body testing position & holding fixture",
                "fixtures": ["Body Holding Position Fixture", "Body Resting Position Socket"],
                "material": "Carbon Steel / Tool Steel"
            },
            {
                "station_id": "STATION_11_1",
                "station_name": "Station 11.1 — Pressing Unit",
                "process": "Pressing unit and seal ring placement",
                "fixtures": ["Pressing Jig", "Seal Ring Holding Socket"],
                "material": "Hardened Alloy Steel"
            },
            {
                "station_id": "VISUAL_BENCH",
                "station_name": "Visual Bench & Vision Tool Bench",
                "process": "Visual Inspection & Optical Measurement",
                "fixtures": ["Vision Tool Fixture", "Inspection Nest"],
                "material": "Anodized Aluminum / SS 304"
            }
        ]
    }
    nap_path = OUTPUT_DIR / "nap_stations.json"
    with open(nap_path, "w", encoding="utf-8") as f:
        json.dump(nap_stations_payload, f, indent=2)
    print(f"Wrote {nap_path}")

if __name__ == "__main__":
    main()
