"""
training/build_crin_knowledge_base.py
======================================
Build the unified CRIN knowledge base from both Excel files:
  1. EDS Consolidation CRIN.xlsx   — 48 components, 2 spectra each, material grades
  2. CRIN_Spectra_Consolidation.xlsx — 12 components, 858 spectra (rich statistical base)

Strategy:
- File 2 provides robust statistical fingerprints (median, IQR, std) for the 12 components
  it covers (these already exist in injector_components.json).
- File 1 provides the full 48-component registry, material grades, and 2 reference spectra
  per component. These are used to build fingerprints for the 36 new components and to
  AUGMENT the 12 existing ones.
- Material Family is assigned from material grade string heuristics.
- Components with <5 spectra are registered as LOW quality (they require more data).
"""

import json
import math
import os
import sys
from datetime import datetime
from pathlib import Path

# Try openpyxl
try:
    import openpyxl
except ImportError:
    print("ERROR: openpyxl not installed. Run: pip install openpyxl")
    sys.exit(1)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = PROJECT_ROOT / "crin_engine" / "knowledge"

# Paths to both Excel files
FILE1 = (
    Path(r"C:\Users\sopan\.gemini\antigravity\brain\0069441d-bab5-400d-9730-29517e0cb8e1")
    / ".user_uploaded"
    / "media_1791863074119.xlsx"
)
FILE2 = (
    Path(r"C:\Users\sopan\.gemini\antigravity\brain\0069441d-bab5-400d-9730-29517e0cb8e1")
    / ".user_uploaded"
    / "media_1791863079199.xlsx"
)

NON_ALLOY_ELEMENTS = {"C", "O", "N", "F", "Ca", "K", "Na", "Cl", "Mg", "Br", "Rb", "Ta"}
ALLOY_ELEMENTS = ["Fe", "Cr", "Mn", "Ni", "Mo", "Cu", "Sn", "Zn", "Si", "Al", "V", "W", "P", "S", "Ti", "Co", "Pb", "Au"]

# ─── Material Grade → Family class mapping ───────────────────────────────────
def infer_family_class(material_body: str, elements: dict) -> str:
    """
    Infer material family class from material grade string and element composition.
    Returns a descriptive family class label.
    """
    mb = str(material_body or "").lower().strip()

    # Polymer / non-metallic
    if "fpm" in mb or "ptfe" in mb or "rubber" in mb or "plastic" in mb or "nylon" in mb:
        return "Polymer / Rubber"
    # Copper alloys
    if "cusn" in mb or "r660" in mb or "cu" in mb:
        if elements and elements.get("Cu", 0) > 20:
            return "Copper-Tin Bronze"
        if elements and elements.get("Sn", 0) > 50:
            return "Tin-based Alloy"

    # Check element-based for copper/tin-dominated spectra
    if elements:
        cu = elements.get("Cu", 0)
        sn = elements.get("Sn", 0)
        fe = elements.get("Fe", 0)
        cr = elements.get("Cr", 0)
        ni = elements.get("Ni", 0)
        mo = elements.get("Mo", 0)
        w = elements.get("W", 0)
        v = elements.get("V", 0)
        si = elements.get("Si", 0)
        mn = elements.get("Mn", 0)

        if sn > 50 or (sn > 20 and cu > 1):
            return "Tin-based Alloy"
        if cu > 20:
            return "Copper-Tin Bronze"

    # High speed steel
    if "s6-5-2" in mb or "sl2b17" in mb or "hss" in mb:
        return "High Speed Steel"
    # Bearing steel 100Cr6
    if "100cr6" in mb or "sl2 b1" in mb or "sl2b1" in mb:
        return "Bearing Steel"
    # Spring steel
    if "vdsicr" in mb or "din 17223" in mb or "din17223" in mb:
        return "Spring Steel"
    # Austenitic stainless steel
    if "18crni" in mb or "sl48" in mb or "x8crni" in mb or "x12crni" in mb or "k12crni" in mb:
        return "Austenitic Stainless Steel"
    # Cr-Mn (case hardening steel)
    if "16mncr" in mb or "16mncrS5" in mb.replace("s","S"):
        return "Cr-Mn Case-Hardening Steel"
    # Cr-Mo structural steel
    if "42crmo" in mb or "50crmo" in mb or "crmo" in mb:
        return "Cr-Mo Structural Steel"
    # Tool steel / die steel
    if "k40crmov" in mb or "k40" in mb:
        return "Cr-Mo-V Tool Steel"
    # Free-cutting / resulphurised
    if "etg" in mb or "etg100" in mb:
        return "Free-Cutting Steel (ETG)"
    if "11smnpb" in mb or "smnpb" in mb:
        return "Free-Cutting Lead Steel"
    if "c45" in mb and ("pb" in mb or "pbk" in mb):
        return "Plain Carbon Steel (Leaded)"
    # Plain carbon steel
    if "c45" in mb or "c60" in mb:
        return "Plain Carbon Steel"
    # No-material fallback by elements
    if elements:
        fe = elements.get("Fe", 0)
        cr = elements.get("Cr", 0)
        ni = elements.get("Ni", 0)
        mo = elements.get("Mo", 0)
        w = elements.get("W", 0)
        v = elements.get("V", 0)
        si = elements.get("Si", 0)
        mn = elements.get("Mn", 0)

        if fe > 50:
            if w > 5 or mo > 4:
                return "High Speed Steel"
            if cr > 3 and ni > 1:
                return "Alloy Steel"
            if cr > 1 and mn > 1:
                return "Cr-Mn Case-Hardening Steel"
            if cr > 1 and mo > 0.5:
                return "Cr-Mo Structural Steel"
            if cr > 1:
                return "Bearing Steel"
            if si > 1:
                return "Spring Steel"
            if mn > 1:
                return "Free-Cutting Steel (ETG)"
            return "Plain Carbon Steel"

    return "Unknown / Insufficient Data"


def infer_material_grade(material_body: str) -> str:
    """Clean and normalize the material grade label."""
    mb = str(material_body or "").strip()
    if mb in ("0", "", "None", "??"):
        return "Unknown"
    # Strip part numbers mixed in
    # e.g. "F00RJ00571, 16MnCr5" -> return both
    return mb


def normalize_to_metal_basis(raw: dict) -> dict:
    """Normalize raw wt% to metal-basis (exclude non-alloy elements)."""
    alloy_sum = sum(v for k, v in raw.items() if k not in NON_ALLOY_ELEMENTS and v > 0)
    if alloy_sum <= 0.01:
        return {}
    return {el: round((raw.get(el, 0.0) / alloy_sum) * 100.0, 4) for el in ALLOY_ELEMENTS}


# ─── Statistics helpers ───────────────────────────────────────────────────────
def quantile(data, q):
    if not data:
        return 0.0
    s = sorted(data)
    n = len(s)
    idx = (n - 1) * q
    lo = int(idx)
    hi = lo + 1
    if hi >= n:
        return s[lo]
    return s[lo] + (idx - lo) * (s[hi] - s[lo])


def compute_stats(values: list) -> dict:
    """Compute descriptive statistics for a list of floats."""
    if not values:
        return {"median": 0, "q1": 0, "q3": 0, "iqr": 0, "mean": 0, "std": 0,
                "min": 0, "max": 0, "sample_count": 0, "frequency": 0, "role": "rare"}
    n = len(values)
    mean = sum(values) / n
    med = quantile(values, 0.5)
    q1 = quantile(values, 0.25)
    q3 = quantile(values, 0.75)
    iqr = q3 - q1
    variance = sum((x - mean) ** 2 for x in values) / max(1, n - 1)
    std = math.sqrt(variance)
    return {
        "median": round(med, 4),
        "q1": round(q1, 4),
        "q3": round(q3, 4),
        "iqr": round(iqr, 4),
        "mean": round(mean, 4),
        "std": round(std, 4),
        "min": round(min(values), 4),
        "max": round(max(values), 4),
        "sample_count": n,
    }


def compute_element_stats(spectra_metal_basis: list, total_spectra: int, el: str) -> dict:
    """
    Compute stats for a single element across all metal-basis normalized spectra.
    Frequency = fraction of spectra where element was measured > 0.
    """
    vals = [sp[el] for sp in spectra_metal_basis if sp.get(el, 0) > 0.01]
    stats = compute_stats(vals)
    freq = len(vals) / max(1, total_spectra)
    stats["frequency"] = round(freq, 4)
    stats["element"] = el

    # Assign role
    if freq >= 0.8:
        role = "expected"
    elif freq >= 0.2:
        role = "common"
    else:
        role = "rare"
    stats["role"] = role
    return stats


def fingerprint_quality(n_spectra: int) -> str:
    if n_spectra >= 20:
        return "HIGH"
    if n_spectra >= 5:
        return "MEDIUM"
    return "LOW"


# ─── Load File 2 (rich spectra) ───────────────────────────────────────────────
def load_file2_spectra() -> dict:
    """
    Load CRIN_Spectra_Consolidation.xlsx, return dict:
    { canonical_id -> list of metal_basis dicts }
    """
    print(f"Loading File 2: {FILE2.name}")
    wb = openpyxl.load_workbook(str(FILE2), read_only=True)
    ws = wb["Spectra"]
    rows = list(ws.iter_rows(values_only=True))
    headers = list(rows[0])
    wb.close()

    comp_idx = headers.index("ComponentName")
    in_stats_idx = headers.index("In stats") if "In stats" in headers else None

    # Map raw component names in File2 to canonical IDs
    NAME_MAP_F2 = {
        "Magnet Sleeve": "MAGNET_SLEEVE",
        "Magnet Core": "MAGNET_CORE",
        "DGV bushing": "DGV_BUSHING",
        "Valve piece": "VALVE_PIECE",
        "Nozzle Needle": "NOZZLE_NEEDLE",
        "Injector Body": "INJECTOR_BODY",
        "Retaining screw": "RETAINING_SCREW",
        "Armature plate": "ARMATURE_PLATE",
        "O Ring": "O_RING",
        "nozzle spring": "NOZZLE_SPRING",
        "Adjusting Disc": "ADJUSTING_DISC",
        "IC stud": "IC_STUD",
    }

    elem_cols = {h: i for i, h in enumerate(headers) if h in ALLOY_ELEMENTS or h in NON_ALLOY_ELEMENTS}

    spectra_by_comp = {}
    for row in rows[1:]:
        if not any(row):
            continue
        comp_raw = str(row[comp_idx] or "").strip()
        cid = NAME_MAP_F2.get(comp_raw)
        if not cid:
            continue

        # Only use "In stats" == "Yes" rows if the column exists
        if in_stats_idx is not None:
            in_stats = str(row[in_stats_idx] or "").strip().lower()
            if in_stats not in ("yes", "y", "1", "true"):
                continue

        raw = {}
        for el, idx in elem_cols.items():
            try:
                v = float(row[idx] or 0)
                if v > 0:
                    raw[el] = v
            except (ValueError, TypeError):
                pass

        mb = normalize_to_metal_basis(raw)
        if mb:
            spectra_by_comp.setdefault(cid, []).append(mb)

    for cid, sps in spectra_by_comp.items():
        print(f"  File2: {cid} -> {len(sps)} in-stats spectra")

    return spectra_by_comp


# ─── Load File 1 (48 components) ─────────────────────────────────────────────
def load_file1_data() -> dict:
    """
    Load EDS Consolidation CRIN.xlsx.
    Returns dict: { raw_name -> {material_body, spectra: [metal_basis_dict]} }
    """
    print(f"\nLoading File 1: {FILE1.name}")
    wb = openpyxl.load_workbook(str(FILE1), read_only=True)
    ws = wb["CRIN EDS"]
    rows = list(ws.iter_rows(values_only=True))
    headers = list(rows[0])
    wb.close()

    comp_idx = headers.index("ComponentName")
    mat_idx = headers.index("Material Body")

    elem_cols = {}
    for i, h in enumerate(headers):
        if h and h not in ("Sr No.", "ComponentName", "Material Body"):
            elem_cols[str(h)] = i

    data = {}
    for row in rows[1:]:
        if not any(row):
            continue
        comp_raw = str(row[comp_idx] or "").strip()
        mat = str(row[mat_idx] or "").strip()

        if not comp_raw or comp_raw == "0":
            continue

        raw = {}
        for el, idx in elem_cols.items():
            try:
                v = float(row[idx] or 0)
                if v > 0:
                    raw[el] = v
            except (ValueError, TypeError):
                pass

        if comp_raw not in data:
            data[comp_raw] = {"material_body": mat if mat and mat != "0" else "", "spectra": []}

        mb = normalize_to_metal_basis(raw)
        if mb:
            data[comp_raw]["spectra"].append(mb)

    print(f"  File1: {len(data)} unique component names found")
    return data


# ─── Canonical ID mapping for all 48 components ───────────────────────────────
# Map File1 display names -> canonical component IDs
CANONICAL_ID_MAP = {
    "Nozzle body": "NOZZLE_BODY",
    "Nozzle Needle": "NOZZLE_NEEDLE",
    "Nozzle Nut": "NOZZLE_NUT",
    "Dowel Pin": "DOWEL_PIN",
    "Dowel Pin- actual by EDS": "DOWEL_PIN_EDS",
    "Intermediate pin": "INTERMEDIATE_PIN",
    "DGV bushing": "DGV_BUSHING",
    "nozzle spring": "NOZZLE_SPRING",
    "Setting Ring Gauge": "SETTING_RING_GAUGE",
    "O Ring": "O_RING",
    "Injector Body": "INJECTOR_BODY",
    "Valve Piston": "VALVE_PISTON",
    "Support Ring": "SUPPORT_RING",
    "Sealing ring": "SEALING_RING",
    "Valve piece": "VALVE_PIECE",
    "Retaining screw": "RETAINING_SCREW",
    "Valve Ball": "VALVE_BALL",
    "Ball guidance": "BALL_GUIDANCE",
    "Armature spring": "ARMATURE_SPRING",
    "Overlift Setting Ring Gauge": "OVERLIFT_SETTING_RING_GAUGE",
    "Armature plate": "ARMATURE_PLATE",
    "Armature bolt": "ARMATURE_BOLT",
    "valve spring": "VALVE_SPRING",
    " valve spring": "VALVE_SPRING",
    "Adjusting Disc": "ADJUSTING_DISC",
    "Winding in Solenoid": "WINDING_IN_SOLENOID",
    "Magnet Core ": "MAGNET_CORE",
    "Magnet Core": "MAGNET_CORE",
    "Magnet Housing": "MAGNET_HOUSING",
    "Magnet Sleeve": "MAGNET_SLEEVE",
    "Solenoid": "SOLENOID",
    "Pin O-ring ": "PIN_O_RING",
    "Pin O-ring": "PIN_O_RING",
    "Terminal": "TERMINAL",
    "Magnet nut": "MAGNET_NUT",
    "Lift Setting ring Gauge": "LIFT_SETTING_RING_GAUGE",
    "Seal Ball": "SEAL_BALL",
    "Grub Screw": "GRUB_SCREW",
    "Connector Pin": "CONNECTOR_PIN",
    "High Pressure Connecter": "HIGH_PRESSURE_CONNECTOR",
    "Edge Filter ": "EDGE_FILTER",
    "Edge Filter": "EDGE_FILTER",
    "Cap Nut": "CAP_NUT",
    "Piston Rod ": "PISTON_ROD",
    "Piston Rod": "PISTON_ROD",
    "Magnet Coil Connector (Internal)": "MAGNET_COIL_CONNECTOR",
    "Magnet Core Coil ": "MAGNET_CORE_COIL",
    "Magnet Core Coil": "MAGNET_CORE_COIL",
    "Magnet Group Plastic Material ": "MAGNET_GROUP_PLASTIC",
    "Magnet Group Plastic Material": "MAGNET_GROUP_PLASTIC",
    "Magnet Threaded Terminal Locking Clip": "MAGNET_TERMINAL_LOCKING_CLIP",
    "Ball (Magnet)": "BALL_MAGNET",
    "Armature Washer ": "ARMATURE_WASHER",
    "Armature Washer": "ARMATURE_WASHER",
    "VFK (Magnet) Spring-Small Dia": "VFK_SPRING_SMALL",
    "Piston Washer (Setting Ring Gauge)": "PISTON_WASHER",
    "IC stud": "IC_STUD",
}

# Display name for each canonical ID
DISPLAY_NAMES = {v: k.strip() for k, v in CANONICAL_ID_MAP.items()}
# Override display names for cleaner presentation
DISPLAY_NAMES.update({
    "NOZZLE_BODY": "Nozzle Body",
    "NOZZLE_NEEDLE": "Nozzle Needle",
    "NOZZLE_NUT": "Nozzle Nut",
    "DOWEL_PIN": "Dowel Pin",
    "DOWEL_PIN_EDS": "Dowel Pin (EDS Identified)",
    "INTERMEDIATE_PIN": "Intermediate Pin",
    "DGV_BUSHING": "DGV Bushing",
    "NOZZLE_SPRING": "Nozzle Spring",
    "SETTING_RING_GAUGE": "Setting Ring Gauge",
    "O_RING": "O-Ring (FPM Rubber)",
    "INJECTOR_BODY": "Injector Body",
    "VALVE_PISTON": "Valve Piston",
    "SUPPORT_RING": "Support Ring",
    "SEALING_RING": "Sealing Ring",
    "VALVE_PIECE": "Valve Piece",
    "RETAINING_SCREW": "Retaining Screw",
    "VALVE_BALL": "Valve Ball",
    "BALL_GUIDANCE": "Ball Guidance",
    "ARMATURE_SPRING": "Armature Spring",
    "OVERLIFT_SETTING_RING_GAUGE": "Overlift Setting Ring Gauge",
    "ARMATURE_PLATE": "Armature Plate",
    "ARMATURE_BOLT": "Armature Bolt",
    "VALVE_SPRING": "Valve Spring",
    "ADJUSTING_DISC": "Adjusting Disc",
    "WINDING_IN_SOLENOID": "Winding in Solenoid",
    "MAGNET_CORE": "Magnet Core",
    "MAGNET_HOUSING": "Magnet Housing",
    "MAGNET_SLEEVE": "Magnet Sleeve",
    "SOLENOID": "Solenoid",
    "PIN_O_RING": "Pin O-Ring",
    "TERMINAL": "Terminal",
    "MAGNET_NUT": "Magnet Nut",
    "LIFT_SETTING_RING_GAUGE": "Lift Setting Ring Gauge",
    "SEAL_BALL": "Seal Ball",
    "GRUB_SCREW": "Grub Screw",
    "CONNECTOR_PIN": "Connector Pin",
    "HIGH_PRESSURE_CONNECTOR": "High Pressure Connector",
    "EDGE_FILTER": "Edge Filter",
    "CAP_NUT": "Cap Nut",
    "PISTON_ROD": "Piston Rod",
    "MAGNET_COIL_CONNECTOR": "Magnet Coil Connector (Internal)",
    "MAGNET_CORE_COIL": "Magnet Core Coil",
    "MAGNET_GROUP_PLASTIC": "Magnet Group Plastic Material",
    "MAGNET_TERMINAL_LOCKING_CLIP": "Magnet Threaded Terminal Locking Clip",
    "BALL_MAGNET": "Ball (Magnet)",
    "ARMATURE_WASHER": "Armature Washer",
    "VFK_SPRING_SMALL": "VFK Spring (Small Dia)",
    "PISTON_WASHER": "Piston Washer (Setting Ring Gauge)",
    "IC_STUD": "IC Stud",
})

# Discriminator elements per family_class
DISCRIMINATORS_BY_FAMILY = {
    "High Speed Steel": ["W", "Mo", "V", "Cr"],
    "Bearing Steel": ["Cr"],
    "Cr-Mn Case-Hardening Steel": ["Cr", "Mn"],
    "Cr-Mo Structural Steel": ["Cr", "Mo"],
    "Cr-Mo-V Tool Steel": ["Cr", "Mo", "V"],
    "Spring Steel": ["Si", "Cr"],
    "Austenitic Stainless Steel": ["Cr", "Ni"],
    "Free-Cutting Steel (ETG)": ["Mn", "P"],
    "Free-Cutting Lead Steel": ["Pb", "Mn"],
    "Plain Carbon Steel": ["Mn"],
    "Plain Carbon Steel (Leaded)": ["Mn", "Pb"],
    "Copper-Tin Bronze": ["Cu", "Sn"],
    "Tin-based Alloy": ["Sn", "Cu"],
    "Polymer / Rubber": ["C", "O", "F"],
    "Unknown / Insufficient Data": [],
}


def build_component_entry(
    cid: str,
    material_body: str,
    spectra_list: list,
    needs_more_data: bool = False,
) -> dict:
    """Build the full component fingerprint entry."""
    display_name = DISPLAY_NAMES.get(cid, cid.replace("_", " ").title())

    # Get first available spectrum elements for family inference
    first_raw = {}
    if spectra_list:
        # spectra_list contains metal_basis dicts
        first_raw = spectra_list[0]

    family_class = infer_family_class(material_body, first_raw)
    material_grade = infer_material_grade(material_body)
    discriminators = DISCRIMINATORS_BY_FAMILY.get(family_class, [])

    n = len(spectra_list)
    quality = fingerprint_quality(n)

    # Build element fingerprints
    elements = {}
    for el in ALLOY_ELEMENTS:
        stats = compute_element_stats(spectra_list, max(n, 1), el)
        # Only include elements that appear in at least one spectrum
        if stats["sample_count"] > 0:
            elements[el] = stats

    # Critical notes
    notes = ""
    if needs_more_data or n == 0:
        notes = "INSUFFICIENT DATA: No reference EDS spectra available. Component registered for completeness. Do not use for confident prediction."
    elif quality == "LOW":
        notes = f"LOW QUALITY fingerprint: only {n} reference spectra available. Predictions may be unreliable. More EDS data required."

    return {
        "component_id": cid,
        "display_name": display_name,
        "raw_name": display_name,
        "material_body": material_grade,
        "material_grade": material_grade,
        "family_class": family_class,
        "sample_count": n,
        "fingerprint_quality": quality if n > 0 else "NO_DATA",
        "discriminator_elements": [d for d in discriminators if d in elements or d in ("C", "O")],
        "critical_notes": notes,
        "data_sufficient": n >= 5,
        "elements": elements,
    }


def merge_spectra(f2_spectra: list, f1_spectra: list) -> list:
    """Merge spectra from both files, File 2 (larger dataset) first."""
    return f2_spectra + f1_spectra


def build_aliases(components: dict) -> dict:
    """Build component_aliases.json from all canonical IDs and display names."""
    aliases = {}
    canonical = {}

    for cid, comp in components.items():
        dname = comp["display_name"]
        fc = comp["family_class"]

        canonical[cid] = {
            "display_name": dname,
            "family_class": fc,
            "material_grade": comp["material_grade"],
        }

        # Add aliases: original display name variants
        for variant in [dname, dname.lower(), dname.upper(), dname.strip()]:
            if variant:
                aliases[variant] = cid

    # Add reverse map from CANONICAL_ID_MAP
    for raw_name, cid in CANONICAL_ID_MAP.items():
        raw_stripped = raw_name.strip()
        for variant in [raw_stripped, raw_stripped.lower(), raw_stripped.upper()]:
            if variant and variant not in aliases:
                aliases[variant] = cid

    return {"version": "2.0.0", "aliases": aliases, "canonical": canonical}


# ─── Main ─────────────────────────────────────────────────────────────────────
def main():
    print("=" * 65)
    print("CRIN Unified Knowledge Base Builder v2.0")
    print("=" * 65)

    # Load both files
    f2_data = load_file2_spectra()  # {cid -> [metal_basis_dicts]}
    f1_data = load_file1_data()     # {raw_name -> {material_body, spectra}}

    # Aggregate all spectra per canonical component
    all_spectra = {}      # cid -> list of metal_basis dicts
    all_materials = {}    # cid -> material_body string

    # First, incorporate File 2 spectra (rich dataset for 12 components)
    for cid, spectra in f2_data.items():
        all_spectra.setdefault(cid, []).extend(spectra)

    # Then incorporate File 1 spectra (2 spectra per component, all 48)
    for raw_name, entry in f1_data.items():
        cid = CANONICAL_ID_MAP.get(raw_name) or CANONICAL_ID_MAP.get(raw_name.strip())
        if not cid:
            print(f"  WARNING: No canonical ID for '{raw_name}' — skipping")
            continue
        # Store material body (from File 1)
        mat = entry["material_body"]
        if mat and mat not in ("0", ""):
            all_materials[cid] = mat
        all_spectra.setdefault(cid, []).extend(entry["spectra"])

    # Build set of ALL 48 expected component IDs
    all_cids = set(CANONICAL_ID_MAP.values())

    print(f"\n{'='*65}")
    print("Building component fingerprints...")
    print(f"{'='*65}")

    components = {}
    for cid in sorted(all_cids):
        spectra = all_spectra.get(cid, [])
        material_body = all_materials.get(cid, "")
        needs_more_data = len(spectra) == 0

        entry = build_component_entry(
            cid=cid,
            material_body=material_body,
            spectra_list=spectra,
            needs_more_data=needs_more_data,
        )
        components[cid] = entry

        quality_str = entry["fingerprint_quality"]
        n = entry["sample_count"]
        fam = entry["family_class"]
        print(f"  {cid:<40} {n:>4} spectra  [{quality_str:<8}]  {fam}")

    total_spectra = sum(c["sample_count"] for c in components.values())

    # ─── Write injector_components.json ──────────────────────────────────────
    kb = {
        "version": "2.0.0",
        "description": "Unified CRIN knowledge base built from EDS Consolidation CRIN.xlsx (48 components) and CRIN_Spectra_Consolidation.xlsx (858 reference spectra). Material-family-first prediction workflow.",
        "source_files": [
            "EDS Consolidation CRIN.xlsx (File 1 — 48 components, 2 spectra each)",
            "CRIN_Spectra_Consolidation.xlsx (File 2 — 12 components, 858 in-stats spectra)",
        ],
        "generated_at": datetime.now().isoformat(),
        "total_components": len(components),
        "total_spectra": total_spectra,
        "components": components,
    }

    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    kb_path = KNOWLEDGE_DIR / "injector_components.json"
    with open(kb_path, "w", encoding="utf-8") as f:
        json.dump(kb, f, indent=2, ensure_ascii=False)
    print(f"\n[OK] Written: {kb_path}")
    print(f"  {len(components)} components | {total_spectra} total spectra")

    # ─── Write component_aliases.json ─────────────────────────────────────────
    aliases_data = build_aliases(components)
    aliases_path = KNOWLEDGE_DIR / "component_aliases.json"
    with open(aliases_path, "w", encoding="utf-8") as f:
        json.dump(aliases_data, f, indent=2, ensure_ascii=False)
    print(f"[OK] Written: {aliases_path}")
    print(f"  {len(aliases_data['aliases'])} aliases | {len(aliases_data['canonical'])} canonical IDs")

    # ─── Summary ──────────────────────────────────────────────────────────────
    print(f"\n{'='*65}")
    print("SUMMARY")
    print(f"{'='*65}")
    no_data = [c for c, d in components.items() if d["sample_count"] == 0]
    low_q = [c for c, d in components.items() if d["fingerprint_quality"] == "LOW"]
    med_q = [c for c, d in components.items() if d["fingerprint_quality"] == "MEDIUM"]
    high_q = [c for c, d in components.items() if d["fingerprint_quality"] == "HIGH"]

    print(f"  Total components: {len(components)}")
    print(f"  HIGH quality (>=20 spectra): {len(high_q)}")
    print(f"  MEDIUM quality (5-19 spectra): {len(med_q)}")
    print(f"  LOW quality (1-4 spectra): {len(low_q)}")
    print(f"  NO DATA (0 spectra): {len(no_data)}")
    if no_data:
        print(f"  Components requiring more data: {no_data}")


if __name__ == "__main__":
    main()
