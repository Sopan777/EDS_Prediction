"""
crin_engine/historic_labels.py
==============================
Normalise the free-text labels that analysts write in CRIN EDS reports
("Chemistry", "Probable injector source", "Location of particle") into the
canonical vocabulary used by the CRIN engine (family codes CRIN-F*, component
IDs from crin_engine/knowledge/injector_components.json).

These functions are used both to build the historic dataset and to evaluate
the engine against it, so they must stay deterministic and dependency free.
"""
from __future__ import annotations

import re
from typing import Dict, List

# ---------------------------------------------------------------------------
# Component name -> component ID.  Ordered: longer / more specific first.
# ---------------------------------------------------------------------------
COMPONENT_PATTERNS: List[tuple] = [
    (r"over\s*-?\s*lift\s*setting", "OVERLIFT_SETTING_RING_GAUGE"),
    (r"lift\s*setting", "LIFT_SETTING_RING_GAUGE"),
    (r"setting\s*(ring|disc|plate)", "SETTING_RING_GAUGE"),
    (r"adjust\w*\s*(disc|plate|shim|washer)?", "ADJUSTING_DISC"),
    (r"armature\s*bolt", "ARMATURE_BOLT"),
    (r"armature\s*(plate|disc)|\barmature\b(?!\s*(bolt|spring|washer|guide))", "ARMATURE_PLATE"),
    (r"armature\s*spring", "ARMATURE_SPRING"),
    (r"armature\s*washer", "ARMATURE_WASHER"),
    (r"armature\s*guide|ball\s*guid\w*", "BALL_GUIDANCE"),
    (r"ball\s*magnet|magnet\s*ball", "BALL_MAGNET"),
    (r"cap\s*nut", "CAP_NUT"),
    (r"connector\s*pin", "CONNECTOR_PIN"),
    (r"dgv|bush\w*", "DGV_BUSHING"),
    (r"dowel", "DOWEL_PIN"),
    (r"edge\s*-?\s*filter|\bfilter\b(?!\s*paper)", "EDGE_FILTER"),
    (r"grub\s*screw", "GRUB_SCREW"),
    (r"h\.?\s*p\.?\s*connector|high\s*press\w*\s*connector|pressure\s*connector", "HIGH_PRESSURE_CONNECTOR"),
    (r"i\.?\s*c\.?\s*stud|inlet\s*connector|\bstud\b", "IC_STUD"),
    (r"(inj\w*\.?\s*)?body(?<!nozzle body)", "INJECTOR_BODY"),
    (r"intermediate\s*pin|inter\.?\s*pin", "INTERMEDIATE_PIN"),
    (r"coil\s*connector|magnet\s*coil\s*connector", "MAGNET_COIL_CONNECTOR"),
    (r"magnet\s*core\s*coil|\bcoil\b", "MAGNET_CORE_COIL"),
    (r"magnet\s*core|\bcore\b", "MAGNET_CORE"),
    (r"magnet\s*group|plastic", "MAGNET_GROUP_PLASTIC"),
    (r"magnet\s*housing|\bhousing\b", "MAGNET_HOUSING"),
    (r"magnet\s*nut|\bnr\s*nut|\bm\.?\s*nut", "MAGNET_NUT"),
    (r"magnet\s*sleeve|\bsleeve\b", "MAGNET_SLEEVE"),
    (r"locking\s*clip|terminal\s*clip", "MAGNET_TERMINAL_LOCKING_CLIP"),
    (r"nozzle\s*body|\bn\.?\s*b\.?\s*(body)?\b(?!\s*seat)", "NOZZLE_BODY"),
    (r"nozzle\s*needle|\bneedle\b", "NOZZLE_NEEDLE"),
    (r"nozzle\s*(retaining\s*)?nut|retaining\s*nut", "NOZZLE_NUT"),
    (r"nozzle\s*spring", "NOZZLE_SPRING"),
    (r"pin\s*o\s*-?\s*ring", "PIN_O_RING"),
    (r"\bo\s*-?\s*ring", "O_RING"),
    (r"piston\s*rod", "PISTON_ROD"),
    (r"piston\s*washer", "PISTON_WASHER"),
    (r"retaining\s*screw", "RETAINING_SCREW"),
    (r"seal\w*\s*ring|seal\s*washer|copper\s*washer", "SEALING_RING"),
    (r"seal\s*ball", "SEAL_BALL"),
    (r"solenoid", "SOLENOID"),
    (r"support\s*ring", "SUPPORT_RING"),
    (r"\bterminal\b", "TERMINAL"),
    (r"valve\s*ball|\bball\b", "VALVE_BALL"),
    (r"valve\s*piece|\bv\.?\s*p\.?\b", "VALVE_PIECE"),
    (r"valve\s*piston|\bpiston\b", "VALVE_PISTON"),
    (r"vfk|small\s*spring", "VFK_SPRING_SMALL"),
    (r"valve\s*spring", "VALVE_SPRING"),
    (r"\bspring\b", "VALVE_SPRING"),
    (r"winding", "WINDING_IN_SOLENOID"),
]
_COMPILED = [(re.compile(p, re.I), cid) for p, cid in COMPONENT_PATTERNS]

_NO_SOURCE = re.compile(r"^\s*(n\.?\s*a\.?|nil|none|-+|\?+|not\s+\w+|no\s+\w+)\s*$", re.I)
# Pseudo component: the analyst explicitly found no direct injector source
NO_INJECTOR_SOURCE = "NO_INJECTOR_SOURCE"


def is_explicit_no_source(text: str) -> bool:
    """'Nil', '--', 'N.A.' in the injector-source cell = analyst ruled out injector parts."""
    return bool(text) and bool(re.match(r"^\s*(n\.?\s*a\.?|nil|none|-+|not\s+\w+|no\s+\w+)\s*$", text, re.I))


def parse_component_sources(text: str) -> List[Dict]:
    """Split a 'Probable injector source' cell into canonical component IDs.

    Keeps report order (analysts list the most likely source first) and
    marks items written with '?' as uncertain.
    """
    if not text or _NO_SOURCE.match(text):
        return []
    clean = text.replace("\u2013", "-").replace("\u2014", "-")
    clean = re.sub(r"(?i)direct\s*sources?\s*:?", "", clean)
    parts = re.split(r"[,;/\n]|\band\b|&|\(\d\)|\d\)", clean)
    out: List[Dict] = []
    seen = set()
    for part in parts:
        p = part.strip(" .:-")
        if not p or _NO_SOURCE.match(p):
            continue
        uncertain = "?" in p
        p_clean = re.sub(r"^\s*\d+\s*[.)]\s*", "", p.replace("?", " "))
        p_clean = re.sub(r"(?<=\s)\d+\s*\.\s*", " ", p_clean)
        # A cell may list several components without separators
        # ("Injector body Magnet Core Magnet Housing"): collect every
        # non-overlapping match, earlier pattern (more specific) wins ties.
        spans: List[tuple] = []
        for prio, (rx, cid) in enumerate(_COMPILED):
            for m in rx.finditer(p_clean):
                if m.end() > m.start():
                    spans.append((m.start(), m.end(), prio, cid))
        spans.sort(key=lambda s: (s[2], s[0]))
        taken: List[tuple] = []
        for s in spans:
            if all(s[1] <= t[0] or s[0] >= t[1] for t in taken):
                taken.append(s)
        for s in sorted(taken):
            cid = s[3]
            if cid not in seen:
                seen.add(cid)
                out.append({"component_id": cid, "raw": p, "uncertain": uncertain})
    return out


def looks_like_component_list(text: str) -> bool:
    """True when a 'Chemistry' cell actually holds a component list (table misalignment)."""
    if not text:
        return False
    if re.search(r"steel|alloy|iron|base|metallic|oxide|ss\s*\d|cr|mn|bronze|refractor", text, re.I) and \
            not re.search(r"injector|magnet|armature|setting|bushing|needle|piston", text, re.I):
        return False
    return len(parse_component_sources(text)) >= 2


# ---------------------------------------------------------------------------
# Chemistry -> chemistry class + CRIN family code
# ---------------------------------------------------------------------------
# (regex, class, family_code). First match wins. Family codes follow
# crin_engine/knowledge/material_families.json; NON_METALLIC/EXTERNAL classes
# have no direct-injector family.
CHEMISTRY_RULES: List[tuple] = [
    (r"non\s*-?\s*metal|carbon\s*(rich|base|flake|/)|^\s*c\s*based?|organic|polymer|plastic|rubber|resin|fibre|fiber|paint|tissue|cotton|grease|baking\s*soda", "ORGANIC", "CRIN-F10"),
    (r"silicon\s*carbide|refractor|oxide|abrasive|ceramic|glass|silica|sand|dust|grind|alumina", "OXIDE_ABRASIVE", "EXTERNAL"),
    (r"cast\s*iron", "CAST_IRON", "EXTERNAL"),
    # "1.5 Mn steel" / "1.2 Mn steel" is how analysts write ETG 100 (DGV bushing)
    (r"1\s*[.,]\s*[2-6]\s*%?\s*mn", "FREE_CUTTING", "CRIN-F1c"),
    (r"^\s*w\s*base|tungsten|carbide", "TUNGSTEN", "EXTERNAL"),
    (r"sl\s*2\s*b\s*17|s\s*6-5-2|hss|high\s*speed|k40crmov|tool\s*steel|w\s*-?\s*mo|mo\s*-?\s*w", "TOOL_HSS", "CRIN-F3"),
    (r"100\s*cr\s*6|sl\s*2\s*b\s*1\b|sl2b1(?!7)|bearing|1\.?5\s*%?\s*cr\b", "CR_BEARING", "CRIN-F2"),
    (r"16\s*mn\s*cr|mn[\s\-%\d.]*cr|cr[\s\-%\d.]*mn|case\s*harden", "CR_MN_CASE", "CRIN-F4"),
    (r"42\s*cr\s*mo|50\s*cr\s*mo|cr\s*-?\s*mo|mo\s*-?\s*cr", "CR_MO", "CRIN-F5"),
    (r"si\s*-?\s*cr|cr\s*-?\s*si|spring\s*steel|vdsicr", "SI_CR_SPRING", "CRIN-F6"),
    (r"stainless|ss\s*\d{3}|cr\s*-?\s*ni|ni\s*-?\s*cr|18\s*cr\s*ni|austenit", "CR_NI_STAINLESS", "CRIN-F7"),
    (r"etg|sl\s*48|free\s*cut|resulph|\bmn\s*-?\s*s\b|s\s*-?\s*mn", "FREE_CUTTING", "CRIN-F1c"),
    (r"lead|\bpb\b", "LEADED_STEEL", "CRIN-F1b"),
    (r"cu\s*-?\s*sn|bronze|brass|cu\s*-?\s*zn|copper|\bcu\b", "COPPER_ALLOY", "CRIN-F8"),
    (r"\bsn\b|\btin\b|solder", "TIN_ALLOY", "CRIN-F9"),
    (r"zn|zinc", "ZINC", "EXTERNAL"),
    (r"plain\s*c|carbon\s*steel|c\s*45|c\s*60|low\s*alloy|\bsteel\b|mn\s*steel", "PLAIN_CARBON", "CRIN-F1a"),
    (r"^\s*iron\b|pure\s*fe|\bfe\b", "IRON", "CRIN-F12"),
    (r"nickel|\bni\b", "NICKEL", "EXTERNAL"),
    (r"al\s*-?\s*si|alumin|\bal\b", "ALUMINIUM", "EXTERNAL"),
]
_CHEM_COMPILED = [(re.compile(p, re.I), c, f) for p, c, f in CHEMISTRY_RULES]


def normalize_chemistry(text: str) -> Dict[str, str]:
    if text:
        text = re.sub(r"[\u2010-\u2015\u2212_]", "-", text)
    if not text or not text.strip() or re.fullmatch(r"[\s\-?.]*", text):
        return {"class": "UNLABELLED", "family_code": ""}
    for rx, cls, fam in _CHEM_COMPILED:
        if rx.search(text):
            return {"class": cls, "family_code": fam}
    return {"class": "OTHER", "family_code": ""}


# ---------------------------------------------------------------------------
# Location
# ---------------------------------------------------------------------------
LOCATION_RULES = [
    (r"z\s*-?\s*hole", "Z_HOLE"),
    (r"n\.?\s*b\.?\s*seat|nozzle\s*seat|seat\s*area", "NB_SEAT"),
    (r"spray\s*hole|nozzle|needle|\bnb\b|pr\.?\s*chamber", "NOZZLE"),
    (r"inlet|i\.?\s*c\.?\s*stud|inj\.?\s*pin|edge\s*filter|bf\s*hole", "INLET"),
    (r"o\s*-?\s*ring", "O_RING_AREA"),
    (r"magnet|armature|coil", "MAGNET_GROUP"),
    (r"valve\s*piece|valve\s*piston|piston|valve|ball", "VALVE_AREA"),
    (r"body|high\s*press", "BODY"),
]
_LOC_COMPILED = [(re.compile(p, re.I), v) for p, v in LOCATION_RULES]


LOCATION_CODES = {v for _, v in LOCATION_RULES} | {"OTHER", "UNKNOWN"}


def normalize_location(text: str) -> str:
    if not text:
        return "UNKNOWN"
    # already a location code (dataset rows, UI selections): keep it. Without this,
    # "NB_SEAT" / "Z_HOLE" / "O_RING_AREA" fall through the regexes (the underscore
    # is not whitespace) and become "OTHER", which drops the location prior.
    if text.strip().upper() in LOCATION_CODES:
        return text.strip().upper()
    for rx, v in _LOC_COMPILED:
        if rx.search(text):
            return v
    return "OTHER"
