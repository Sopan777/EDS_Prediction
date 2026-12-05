"""
rule_engine/external_sources.py
===============================
Vocabulary of *probable external sources*: where a particle came from when it did not come
from the injector itself (fuel-line parts such as the high-pressure pipe, plant equipment,
process media). Shared by the CRI and CRIN historic models.

The analysts write the "Probable external source" cell as free text, for example
``"HPP, HPP sleeve , union nut"`` or ``"General purpose tanks and pipes."``.
``parse_external_sources`` turns it into an ordered list of source ids (most likely first);
a trailing "?" marks a source as uncertain. ``"--"``, ``"Nil"`` and ``"N.A."`` mean the
analyst found no external source; ``"??"`` and ``"refer comment ..."`` carry no label.
"""
from __future__ import annotations

import re
from typing import Dict, List, Tuple

NO_EXTERNAL_SOURCE = "NO_EXTERNAL_SOURCE"

# id -> display name. Order of the patterns below matters (first match per fragment wins).
SOURCES: Dict[str, str] = {
    "HPP": "High Pressure Pipe (HPP)",
    "HPP_SLEEVE": "HPP Sleeve",
    "HPP_UNION_NUT": "HPP / Union Nut",
    "HP_CONNECTOR": "High Pressure Connector",
    "INLET_CONNECTOR": "Inlet Connector",
    "COUPLING": "Coupling / Cu-Brass Fitting",
    "TANKS_PIPES": "General-purpose Tanks & Pipes",
    "JIGS_FIXTURES_TOOLS": "Jigs, Fixtures, Tables & Tools",
    "DIRT_DUST": "Dirt, Dust & Sand",
    "GRINDING_BLASTING": "Grinding Wheel / Shot-blasting Media",
    "FIBRES_PAPER": "Cotton, Tissue, Filter Paper & Threads",
    "PAINT": "Paint / Glue",
    "ENGINE_CASTINGS": "Engine Blocks & Castings",
    "FUEL_CONTAMINANTS": "Fuel / Fuel-tank Contaminants",
    "MAGNETS": "Magnets / Sintered Parts",
    "PLASTICS_SEALS": "Plastics, Gaskets & Seals",
    "PLATED_PARTS": "Plated Components",
    "MACHINE_PARTS": "Other Machine Parts",
}
NO_EXTERNAL_NAME = "No external source (analyst ruled it out)"

_RULES: List[Tuple[str, str]] = [
    (r"\bh+h?pp\s*sleeves?\b|\bhhp\s*sleeves?\b|^\s*sleeves?\b|union\s*nut\s*,\s*sleeve", "HPP_SLEEVE"),
    (r"\bh+pp\s*(union\s*)?nut\b|\bunion\s*(external\s*)?nut\b", "HPP_UNION_NUT"),
    (r"\bh+pp\b|high\s*pressure\s*pipe", "HPP"),
    (r"h(igh|i)\s*-?\s*pressure\s*connector|\bhpc\b", "HP_CONNECTOR"),
    (r"inlet\s*connector", "INLET_CONNECTOR"),
    (r"coupling|brass\s*nut", "COUPLING"),
    (r"grind|shot\s*(blast|peen)|shor\s*blast|grits?\b|abrasive|honing", "GRINDING_BLASTING"),
    (r"dirt|dirst|dust(?!er)|sand\b|soil|muck", "DIRT_DUST"),
    (r"cotton|tissue|paper|stationa?ry|lint|thread|cloth|duster|cellulose|filters?\b|hair|brush|nylon|corrugated", "FIBRES_PAPER"),
    (r"paint|glue|loctite", "PAINT"),
    (r"engine|cylinder\s*head|cast\s*iron|casting|die\s*cast|manifold|turbo|fly\s*wheel|machine\s*bed|alumin", "ENGINE_CASTINGS"),
    (r"fuel|diesel|salts?\b|baking\s*soda", "FUEL_CONTAMINANTS"),
    (r"magnet|hexaferrite|sintered", "MAGNETS"),
    (r"plastic|vci|gasket|o\s*ring|viton|composite", "PLASTICS_SEALS"),
    (r"plat(ed|ing)|electrodeposit", "PLATED_PARTS"),
    (r"tank|pipe|container|elbow|reducer|flange", "TANKS_PIPES"),
    (r"jig|fixture|fixtue|table|tool|plier|wrench|spanner|allen|drill|taps?\b|cutter|punch|chisel|dies?\b|"
     r"general\s*p\W*purpose|cutlery|scissor|bushing", "JIGS_FIXTURES_TOOLS"),
    (r"gear|shaft|connecting\s*rod|bolt|fastener|bearing|wheel\s*hub|transmission|furnace|burner|boiler|"
     r"heat\s*exchanger|piston|shim|pump|valve", "MACHINE_PARTS"),
    (r"rust|iron\s*oxide|fe2o3|phosphate", "TANKS_PIPES"),
]
_COMPILED = [(re.compile(p, re.I), sid) for p, sid in _RULES]
_NONE = re.compile(r"^[\s'‘’`\-–—]*$|^\s*(nil|n\.?\s*a\.?|none|not\s*applicable)\s*\.?\s*$", re.I)
_NO_LABEL = re.compile(r"^[\s?]*$|refer\s*comment|to\s*be\s*(confirmed|discussed)", re.I)


def is_no_external_source(text: str) -> bool:
    """True when the analyst wrote that there is no external source ("--", "Nil", "N.A.")."""
    t = (text or "").strip()
    return bool(t) and bool(_NONE.match(t))


def parse_external_sources(text: str) -> Dict[str, List[str]]:
    """``{"sources": [...], "uncertain": [...], "unresolved": [...]}`` for one label cell.

    ``sources`` keeps the analyst's order and contains each id once. A fragment ending in
    "?" adds its source to ``uncertain`` as well.
    """
    out = {"sources": [], "uncertain": [], "unresolved": []}
    t = (text or "").strip()
    if not t or is_no_external_source(t) or _NO_LABEL.search(t) and not re.search(r"[a-z]{3}", t, re.I):
        return out
    if is_no_external_source(t):
        return out
    # "general purpose" alone qualifies the next words; split on list separators only
    fragments = re.split(r"[,;/]|\band\b|\bor\b|\betc\b|\n", t, flags=re.I)
    for frag in fragments:
        f = frag.strip(" .\t'‘’")
        if not f or _NO_LABEL.match(f):
            continue
        hit = None
        for rx, sid in _COMPILED:
            if rx.search(f):
                hit = sid
                break
        if hit is None:
            if re.search(r"general\s*purpose\s*steel|steel", f, re.I):
                hit = "JIGS_FIXTURES_TOOLS"
            else:
                if re.search(r"[a-z]{3}", f, re.I):
                    out["unresolved"].append(f.lower()[:60])
                continue
        if hit not in out["sources"]:
            out["sources"].append(hit)
        if "?" in frag and hit not in out["uncertain"]:
            out["uncertain"].append(hit)
    return out


def display_name(source_id: str) -> str:
    if source_id == NO_EXTERNAL_SOURCE:
        return NO_EXTERNAL_NAME
    return SOURCES.get(source_id, source_id.replace("_", " ").title())
