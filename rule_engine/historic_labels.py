"""
rule_engine/historic_labels.py
==============================
Normalise the free-text labels in CRI analyst reports ("Chemistry",
"Probable injector source", "Location") into the CRI vocabulary:

* component ids from ``rule_engine/knowledge/component_fingerprints.json``
  (``CRI_INJECTOR_BODY``, ``IC_STUD``, ``MAGNET_CORE`` ...)
* family ids from ``rule_engine/knowledge/materials.json`` (``F1a`` ... ``F8b``)
  plus ``EXTERNAL`` for materials that are not injector steel (refractory,
  Al alloy, polymer, oxide ...)

Rules of the mapping:

* No label is invented. A token that matches no pattern is kept in
  ``unresolved`` so the build log shows what was not mapped.
* "NHB" and a bare "Body" are recorded as ``CRI_INJECTOR_BODY`` but also in
  ``uncertain``: the CRI component registry draft lists them as an open
  question (NHB = nozzle holder body). They still count for hit@k, as the
  CRIN harness does for its uncertain labels.
* Chemistry text that names no CRI family (Cr-Mn, Cr-Ni case-hardening,
  brass ...) maps to "" (no family label) rather than to the nearest family.

Stdlib only, deterministic. The CRIN equivalent is
``crin_engine/historic_labels.py``; that file is not changed.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# Components. Ordered: more specific patterns first. (pattern, id, uncertain)
# ---------------------------------------------------------------------------
COMPONENT_PATTERNS: List[Tuple[str, str, bool]] = [
    (r"armature\s*plate|a\.?\s*h\.?\s*plate|\barmature\s*disc", "ARMATURE_PLATE", False),
    (r"armature\s*guide", "ARMATURE_GUIDE", False),
    (r"armature\s*bolt", "ARMATURE_BOLT", False),
    (r"armature\s*spring", "ARMATURE_SPRING", False),
    (r"armature\s*shim", "ARMATURE_SHIM", False),
    (r"ball\s*guid\w*", "BALL_GUIDE", False),
    (r"back\s*-?\s*flow\s*tube|\bbft\b", "BACK_FLOW_TUBE", False),
    (r"clamping\s*saddle", "CLAMPING_SADDLE", False),
    (r"\bvfk\b(\s*shim)?", "VFK_SHIM", False),
    (r"\bdfk\s*spring", "DFK_SPRING", False),
    (r"\bufk\s*spring", "UFK_SPRING", False),
    (r"\bdfk\b(\s*shim)?", "DFK_SHIM", False),
    (r"\brls\b(\s*shim)?", "RLS_SHIM", False),
    (r"\bc\s*-?\s*shim", "C_SHIM", False),
    (r"dowel\s*pin", "DOWEL_PIN", False),
    (r"guide\s*bush", "GUIDE_BUSH", False),
    (r"\bhp\s*seal\w*|high\s*pressure\s*seal\w*", "HP_SEALING", False),
    (r"i\.?\s*c\.?\s*stud|\bicstud\b", "IC_STUD", False),
    (r"locking\s*sleeve", "LOCKING_SLEEVE", False),
    (r"magnet\s*coil", "MAGNET_COIL", False),
    (r"magnet\s*core|\bcore\b", "MAGNET_CORE", False),
    (r"magnet\s*housing", "MAGNET_HOUSING", False),
    (r"\bn\.?\s*r\.?\s*nut\b", "NR_NUT", False),
    (r"nozzle\s*spring", "NOZZLE_SPRING", False),
    (r"\bpille\b", "PILLE", False),
    (r"support\s*seal\w*", "SUPPORT_SEALING", False),
    (r"valve\s*nut", "VALVE_NUT", False),
    (r"valve\s*piece", "VALVE_PIECE", False),
    (r"valve\s*piston", "VALVE_PISTON", False),
    (r"valve\s*spring", "VALVE_SPRING", False),
    (r"blade\s*terminal", "BLADE_TERMINAL", False),
    (r"seal\w*\s*ring", "CRI_SEALING_RING", False),
    (r"inj\w*\.?\s*body|injector\b(?!\s*(no|number))", "CRI_INJECTOR_BODY", False),
    (r"\bnhb\b|nozzle\s*holder\s*body", "CRI_INJECTOR_BODY", True),
    (r"^\s*body\s*$", "CRI_INJECTOR_BODY", True),
    (r"\bshim\b", "CRI_SHIM", False),
    # Historic-only component ids: analysts name these parts but the CRI
    # reference workbook has no fingerprint for them, so only the historic
    # model can suggest them (they are in HISTORIC_ONLY_COMPONENTS).
    (r"inlet\s*connector", "IC_STUD", False),
    (r"nozzle\s*body", "NOZZLE_BODY", False),
    (r"nozzle\s*needle|^\s*needle\s*$", "NOZZLE_NEEDLE", False),
    (r"nozzle\s*nut", "NOZZLE_NUT", False),
    (r"magnet\s*nut", "MAGNET_NUT", False),
    (r"dgv\s*bush\w*|^\s*bush\w*\s*$", "DGV_BUSHING", False),
    (r"valve\s*ball", "VALVE_BALL", False),
    (r"\bvss\b", "VSS", False),
    (r"retaining\s*screw|straining\s*screw", "RETAINING_SCREW", False),
    (r"bar\s*filter(\s*core)?|edge\s*filter|filter\s*rod|^\s*filter\s*$", "EDGE_FILTER", False),
    (r"fixing\s*pin", "FIXING_PIN", False),
    (r"copper\s*(washer|shim)", "CRI_SEALING_RING", False),
]
HISTORIC_ONLY_COMPONENTS = {"NOZZLE_BODY", "NOZZLE_NEEDLE", "NOZZLE_NUT", "MAGNET_NUT", "DGV_BUSHING", "VALVE_BALL",
                            "VSS", "RETAINING_SCREW", "EDGE_FILTER", "FIXING_PIN"}
NO_INJECTOR_SOURCE = "NO_INJECTOR_SOURCE"
_COMPILED = [(re.compile(p, re.I), cid, unc) for p, cid, unc in COMPONENT_PATTERNS]

_SPLIT = re.compile(r"[,;/&+\n]|\band\b|\s-\s|\.\s", re.I)
_NO_SOURCE = re.compile(r"^\s*(n\.?\s*a\.?|nil|none|-+|not\s+\w+|no\s+\w+)\s*$", re.I)


def is_explicit_no_source(text: str) -> bool:
    """'Nil', '--', 'N.A.' = the analyst ruled out an injector source."""
    return bool(text) and bool(_NO_SOURCE.match(text))


def parse_cri_component_sources(text: Optional[str]) -> Dict[str, List[str]]:
    """Map the injector-source cell to ordered CRI component ids.

    Returns ``{"components": [...], "uncertain": [...], "unresolved": [...]}``.
    Order follows the analyst's list (first = most likely); duplicates dropped.
    """
    out: Dict[str, List[str]] = {"components": [], "uncertain": [], "unresolved": []}
    if not text:
        return out
    s = str(text).replace("\u00fb", "-").replace("\u2013", "-")
    if is_explicit_no_source(s):
        return out
    for raw in _SPLIT.split(s):
        tok = re.sub(r"\s+", " ", raw).strip(" .-?:()").strip()
        if not tok:
            continue
        hit = None
        for rx, cid, unc in _COMPILED:
            if rx.search(tok):
                hit = (cid, unc)
                break
        if hit is None:
            if tok.lower() not in out["unresolved"]:
                out["unresolved"].append(tok.lower())
            continue
        cid, unc = hit
        if cid not in out["components"]:
            out["components"].append(cid)
        if unc and cid not in out["uncertain"]:
            out["uncertain"].append(cid)
    return out


# ---------------------------------------------------------------------------
# Chemistry -> CRI family id (ordered, first match wins)
# ---------------------------------------------------------------------------
CHEMISTRY_RULES: List[Tuple[str, str]] = [
    # non-injector / non-metallic material first
    (r"non\s*-?\s*metal|polymer|rubber|plastic|fibre|fiber|organic|carbon\s*base\s*non|dirt|dust|deposit|calcium|oxides?\b|nickel\s*plat|metal\s*matrix", "EXTERNAL"),
    # "Carbon base" (threads, flakes, filter-paper lint) is an organic carbon particle, not carbon
    # steel; the CRIN mapping already reads it this way and the spectra are C/O with no metal.
    (r"car?b?on\s*base(?![^,;]*steel)", "EXTERNAL"),
    (r"refractor|silica|alumina|al\s*oxide|oxide\s*of\s*al|ceramic|hexaferrite|sm\s*-?\s*co", "EXTERNAL"),
    (r"alumin|\bal\s*-?\s*si\b|\bal\s*alloy|\bal\s*base", "EXTERNAL"),
    # coatings
    (r"zn\s*-?\s*p\b|znp|zinc\s*phosph|zinc\s*-\s*mn|zn\s*-\s*mn", "F8b"),
    (r"\bzn\b|zinc", "F8a"),
    # Cu, Ni, Au
    (r"cu\s*-?\s*sn|bronze|brass|copper|\bcu\b", "F6a"),
    (r"\bni\s*base|nickel\s*base", "F5"),
    (r"\bau\b|gold", "F7"),
    # steels
    (r"\bss\b|stainless|30[24]|18\s*/\s*8|austenit", "F4"),
    (r"sl\s*2\s*b\s*17|sl\s*4\s*b\s*2|high\s*speed|\bhss\b|\bm2\b|tool\s*steel", "F3"),
    (r"100\s*cr\s*6|bearing\s*steel|sl\s*2\s*b\s*1\b", "F2"),
    (r"spring\s*steel|si\s*-?\s*cr|cr\s*-?\s*si|vd\s*si\s*cr", "F1c"),
    (r"1\.[1-9]\s*mn|etg\s*-?\s*100|resulph", "F1b"),
    (r"cr\W*mn|cr\W*si\W*mn|20\s*mn\s*cr|low\s*alloy", "CRMN"),
    (r"sl\s*48", "F1b"),
    (r"leaded|plain\s*c|plain\s*carbon|palin\s*carbon|carbon\s*(base\s*)?steel|iron|\bfe\b", "F1a"),
]
_CHEM = [(re.compile(p, re.I), fam) for p, fam in CHEMISTRY_RULES]
#: Text that names a steel with no CRI family (kept unlabelled, not forced).
_NO_CRI_FAMILY = re.compile(r"cr\W*ni\b|ni\W*cr\b", re.I)
#: Historic-only material classes (Cr-Mn low-alloy steel): analysts report them, the CRI rule families do not describe them.
EXTRA_CLASSES = {"CRMN": {"label": "Cr-Mn low-alloy steel (case-hardening / structural)", "grade": "16MnCr5 / 20MnCr5 class"}}


def normalize_cri_chemistry(text: Optional[str]) -> str:
    """Analyst chemistry cell -> CRI family id ('' when no family applies)."""
    if not text:
        return ""
    s = str(text).replace("\u00fb", "-").strip()
    if not s or s.lower() == "nan":
        return ""
    if _NO_CRI_FAMILY.search(s):
        return ""
    for rx, fam in _CHEM:
        if rx.search(s):
            return fam
    return ""


# ---------------------------------------------------------------------------
# Location -> CRI location group (used by the CRI particle model priors)
# ---------------------------------------------------------------------------
LOCATION_RULES: List[Tuple[str, str]] = [
    (r"z\s*-?\s*hole", "Z_HOLE"),
    (r"n\.?\s*b\.?\s*seat|needle\s*seat|nozzle\s*(body\s*)?seat|\bnb\b", "NB_SEAT"),
    (r"i\.?\s*c\.?\s*stud|icstud|inlet", "IC_STUD"),
    (r"a\.?\s*h\.?\s*plate|armature", "ARMATURE"),
    (r"vfk|spring", "VFK_SPRING"),
    (r"magnet", "MAGNET_GROUP"),
    (r"valve\s*piece|valve\s*seat|\bvp\b", "VALVE_PIECE"),
    (r"bar\s*filter|\bbft\b|edge\s*filter|filter", "BAR_FILTER"),
    (r"o\s*-?\s*ring", "O_RING"),
]
_LOC = [(re.compile(p, re.I), g) for p, g in LOCATION_RULES]


LOCATION_GROUPS = {g for _, g in LOCATION_RULES} | {"OTHER"}


def normalize_cri_location(text: Optional[str]) -> str:
    if not text:
        return "OTHER"
    s = str(text)
    if s in LOCATION_GROUPS:  # already normalised
        return s
    for rx, g in _LOC:
        if rx.search(s):
            return g
    return "OTHER"


# ---------------------------------------------------------------------------
# Complaint ids
# ---------------------------------------------------------------------------
_COMPLAINT = re.compile(r"CRI\s*[\.\s]\s*([IZ])\s*\.?\s*(\d{2})\s*[\.\-\s]\s*(\d{1,3})", re.I)


def cri_complaint_id(name: Optional[str], header: Optional[str] = None, report_no: Optional[str] = None) -> str:
    """'0Km CRI.I. 24-51 ...doc' -> 'CRI.I.24-51'; 'CRI.Z. 25-09' -> 'CRI.Z.25-09'."""
    for text in (name, header):
        if not text:
            continue
        m = _COMPLAINT.search(str(text))
        if m:
            kind, yy, nn = m.group(1).upper(), m.group(2), int(m.group(3))
            return f"CRI.{kind}.{yy}-{nn:02d}"
    if report_no and str(report_no).strip() and str(report_no).lower() != "nan":
        return "RPT:" + str(report_no).strip().lstrip(":")
    return "UNK:" + (str(name or "").strip() or "unknown")
