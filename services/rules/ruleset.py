"""
services/rules/ruleset.py
=========================
Rule-set service: resolve the active rule set of a
workspace, turn its sparse overrides into in-memory engine inputs, and save /
reset / activate immutable versions.

Nothing here writes a knowledge file. Overrides are applied to deep copies of
the shipped files:

* CRI  -> ``build_cri_kb(rules)``        a ``rule_engine.scoring.KnowledgeBase``
          ``cri_scoring_params(rules)``  a ``rule_engine.scoring.ScoringParams``
          ``cri_component_tiers(rules)`` allowed component ids per tier
* CRIN -> ``build_crin_families(rules)`` the ``families`` dict of material_families.json
          ``crin_particle_params(rules)`` a ``crin_engine.particle.CrinParticleParams``

Version 0 is the virtual "shipped defaults" rule set: it is returned when a
workspace has no saved row or its table does not exist yet (fresh install).
"""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_DB = {"cri": "default", "crin": "crin"}
# CRI default switched to the historic particle model with rule-engine fallback after the grouped-CV
# comparison on the full CRI report set (docs/cri_engine_comparison.md): family acc 0.57 -> 0.78, hit@3 0.39 -> 0.81.
SHIPPED_ENGINE = {"cri": "historic_model", "crin": "combined"}
ENGINE_LABELS = {
    "cri": {
        "rule_engine": "Rule engine (material family bands + component fingerprints)",
        "historic_model": "Historic CRI particle model (analyst reports), rule engine when it abstains",
        "combined": "Rule-engine family with historic re-ranking of components",
    },
    "crin": {
        "rule_engine": "Rule engine (spectrum-level family + component scoring)",
        "historic_model": "Historic CRIN particle model (analyst reports)",
        "combined": "Historic particle model with rule-engine fallback",
    },
}
KNOWLEDGE_FILES = {
    "cri": ["rule_engine/knowledge/materials.json", "rule_engine/knowledge/component_fingerprints.json",
            "rule_engine/knowledge/cri_historic_model.json"],
    "crin": ["crin_engine/knowledge/material_families.json", "crin_engine/knowledge/injector_components.json",
             "crin_engine/knowledge/crin_historic_model.json"],
}


class RuleSetValidationError(ValueError):
    def __init__(self, errors: List[Dict[str, str]]):
        super().__init__(f"{len(errors)} invalid rule setting(s)")
        self.errors = errors


@dataclass(frozen=True)
class EffectiveRules:
    workspace: str
    id: Optional[int]
    version: Optional[int]
    checksum: str
    defaults_checksum: str
    engine: str
    overrides_json: str = "{}"
    is_default: bool = True
    saved: bool = True
    created_at: str = ""
    name: str = ""

    @property
    def overrides(self) -> Dict[str, Any]:
        return json.loads(self.overrides_json)

    def meta(self) -> Dict[str, Any]:
        out = {
            "workspace": self.workspace, "id": self.id, "version": self.version,
            "checksum": self.checksum, "defaultsChecksum": self.defaults_checksum,
            "isDefault": self.is_default,
        }
        if not self.saved:
            out["unsaved"] = True
        return out

    def engine_meta(self) -> Dict[str, str]:
        return {"id": self.engine, "label": ENGINE_LABELS[self.workspace].get(self.engine, self.engine)}


# ---------------------------------------------------------------------------
# checksums
# ---------------------------------------------------------------------------
def _canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


@lru_cache(maxsize=4)
def defaults_checksum(workspace: str) -> str:
    h = hashlib.sha256()
    for rel in KNOWLEDGE_FILES[workspace]:
        p = ROOT / rel
        h.update(rel.encode())
        if p.exists():
            h.update(p.read_bytes())
    return h.hexdigest()


def ruleset_checksum(workspace: str, overrides: Dict[str, Any], engine: str) -> str:
    return hashlib.sha256(_canonical({"w": workspace, "o": overrides, "e": engine,
                                      "d": defaults_checksum(workspace)}).encode()).hexdigest()


def clear_caches() -> None:
    _cri_kb_cached.cache_clear()
    _crin_families_cached.cache_clear()


# ---------------------------------------------------------------------------
# resolving the active rule set
# ---------------------------------------------------------------------------
def _model(workspace: str):
    if workspace == "cri":
        from apps.rules.models import CRIRuleSet
        return CRIRuleSet
    from apps.crin.models import CRINRuleSet
    return CRINRuleSet


def default_rules(workspace: str) -> EffectiveRules:
    eng = SHIPPED_ENGINE[workspace]
    return EffectiveRules(workspace=workspace, id=None, version=0, checksum=ruleset_checksum(workspace, {}, eng),
                          defaults_checksum=defaults_checksum(workspace), engine=eng, is_default=True)


def _from_row(workspace: str, row) -> EffectiveRules:
    overrides = row.get_overrides()
    return EffectiveRules(
        workspace=workspace, id=row.id, version=row.version, checksum=row.checksum,
        defaults_checksum=row.defaults_checksum, engine=row.engine, overrides_json=_canonical(overrides),
        is_default=(not overrides and row.engine == SHIPPED_ENGINE[workspace]),
        created_at=row.created_at, name=row.name,
    )


def get_active_ruleset(workspace: str) -> EffectiveRules:
    """Active rule set of the workspace, or the virtual version 0 (shipped defaults)."""
    try:
        row = _model(workspace).objects.using(WORKSPACE_DB[workspace]).filter(is_active=True).first()
    except Exception:  # table missing (fresh install / migrations not applied)
        row = None
    return _from_row(workspace, row) if row is not None else default_rules(workspace)


def effective_from_overrides(workspace: str, overrides: Dict[str, Any], engine: Optional[str] = None) -> EffectiveRules:
    """An unsaved rule set (candidate scoring, previews, tests). Validated first."""
    from apps.rules.schema import validate_overrides

    errors = validate_overrides(workspace, overrides)
    if errors:
        raise RuleSetValidationError(errors)
    eng = engine or overrides.get("engine") or SHIPPED_ENGINE[workspace]
    clean = {k: v for k, v in overrides.items() if k != "engine"}
    return EffectiveRules(workspace=workspace, id=None, version=None, checksum=ruleset_checksum(workspace, clean, eng),
                          defaults_checksum=defaults_checksum(workspace), engine=eng, overrides_json=_canonical(clean),
                          is_default=(not clean and eng == SHIPPED_ENGINE[workspace]), saved=False)


def resolve(workspace: str, ruleset: Any = None) -> EffectiveRules:
    """Accept None (active), an EffectiveRules, or a dict of overrides."""
    if ruleset is None:
        return get_active_ruleset(workspace)
    if isinstance(ruleset, EffectiveRules):
        return ruleset
    if isinstance(ruleset, dict):
        return effective_from_overrides(workspace, ruleset)
    raise TypeError("ruleset must be None, EffectiveRules or a dict of overrides")


# ---------------------------------------------------------------------------
# CRI: knowledge base, scoring parameters, component tiers
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _materials() -> Dict[str, Any]:
    return json.loads((ROOT / "rule_engine/knowledge/materials.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _cri_fp_names() -> Dict[str, str]:
    data = json.loads((ROOT / "rule_engine/knowledge/component_fingerprints.json").read_text(encoding="utf-8"))
    return {cid: fp.get("display_name", cid) for cid, fp in (data.get("components") or data).items()}


def cri_ratio_entry(r: Dict[str, Any]) -> Dict[str, Any]:
    """Rule-set ratio ({num, den, min, max, note}) in the shape of materials.json."""
    return {"ratio": f"{r['num']}/{r['den']}", "min": float(r["min"]), "max": float(r["max"]),
            "rationale": str(r.get("note") or "")}


def normalize_ratios(workspace: str, raw: Any) -> List[Dict[str, Any]]:
    """Shipped ratios of a family as the common {num, den, min, max, note} list."""
    out: List[Dict[str, Any]] = []
    for r in raw or []:
        if not isinstance(r, dict):
            continue
        if workspace == "cri":
            num, _, den = str(r.get("ratio", "")).partition("/")
            note = r.get("rationale", "")
        else:
            num, den, note = r.get("num", ""), r.get("den", ""), r.get("note", "")
        out.append({"num": num.strip(), "den": den.strip(), "min": r.get("min", 0.0),
                    "max": r.get("max", 999.0), "note": note or ""})
    return out


def build_cri_kb_data(overrides: Dict[str, Any]) -> Dict[str, Any]:
    data = copy.deepcopy(_materials())
    fams = data.get("families", {})
    names = _cri_fp_names()
    for fid, spec in (overrides.get("families") or {}).items():
        if fid not in fams:
            continue
        if spec.get("enabled") is False:
            del fams[fid]
            continue
        fam = fams[fid]
        if "ratios" in spec:
            fam["ratios"] = [cri_ratio_entry(r) for r in spec["ratios"]]
        for el, band in (spec.get("element_bands") or {}).items():
            cur = fam.setdefault("elements", {}).setdefault(el, {"band_wt": [0.0, 100.0], "required": False})
            lo, hi = cur.get("band_wt", [0.0, 100.0])
            cur["band_wt"] = [float(band.get("min", lo)), float(band.get("max", hi))]
            if "required" in band:
                cur["required"] = bool(band["required"])
            cur.setdefault("mean_wt", (cur["band_wt"][0] + cur["band_wt"][1]) / 2.0)
        if "components" in spec or "low_prior_components" in spec:
            sup = list(spec.get("components", []))
            low = list(spec.get("low_prior_components", []))
            fam["components"] = [names.get(c, c) for c in sup + low]
            fam["components_tier"] = {"supported": sup, "low_prior": low}
    return data


@lru_cache(maxsize=16)
def _cri_kb_cached(checksum: str, overrides_json: str):
    from rule_engine.scoring import KnowledgeBase, get_knowledge_base

    overrides = json.loads(overrides_json)
    if not overrides:
        return get_knowledge_base()
    return KnowledgeBase(build_cri_kb_data(overrides))


def build_cri_kb(rules: EffectiveRules):
    return _cri_kb_cached(rules.checksum, rules.overrides_json)


def cri_scoring_params(rules: EffectiveRules):
    from rule_engine.scoring import current_params

    p = current_params()
    a = (rules.overrides.get("abstention") or {}).get("cri") or {}
    repl = {}
    if "min_compatibility" in a:
        repl["min_compatibility"] = float(a["min_compatibility"])
    if "min_margin" in a:
        repl["min_margin"] = float(a["min_margin"])
    if "min_evidence" in a:
        repl["min_evidence"] = float(a["min_evidence"])
    return p.replace(**repl) if repl else p


def cri_component_thresholds(rules: EffectiveRules) -> Tuple[float, float]:
    a = (rules.overrides.get("abstention") or {}).get("cri") or {}
    return float(a.get("component_min_compatibility", 0.3)), float(a.get("component_min_margin", 0.10))


def cri_component_tiers(rules: EffectiveRules, family_ids: List[str]) -> Optional[Dict[str, List[str]]]:
    """Allowed component ids for the candidate families, or None when no family
    of ``family_ids`` has a component-list override (shipped behaviour)."""
    fams = rules.overrides.get("families") or {}
    if not any("components" in fams.get(f, {}) or "low_prior_components" in fams.get(f, {}) for f in family_ids):
        return None
    from rule_engine.historic_particle import family_components

    shipped = family_components()
    sup: List[str] = []
    low: List[str] = []
    for f in family_ids:
        spec = fams.get(f, {})
        if "components" in spec or "low_prior_components" in spec:
            s, lp = spec.get("components", []), spec.get("low_prior_components", [])
        else:
            s, lp = shipped.get(f, []), []
        sup += [c for c in s if c not in sup]
        low += [c for c in lp if c not in low and c not in sup]
    return {"supported": sup, "low_prior": low}


def cri_component_prior_weight(rules: EffectiveRules, default: float = 0.75) -> float:
    return float(rules.overrides.get("component_prior_weight", default))


# ---------------------------------------------------------------------------
# CRIN: families and particle parameters
# ---------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _crin_families_shipped() -> Dict[str, Any]:
    return json.loads((ROOT / "crin_engine/knowledge/material_families.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=16)
def _crin_families_cached(checksum: str, overrides_json: str) -> Dict[str, Any]:
    overrides = json.loads(overrides_json)
    data = copy.deepcopy(_crin_families_shipped())
    fams = data.get("families", {})
    for fid, spec in (overrides.get("families") or {}).items():
        if fid not in fams:
            continue
        if spec.get("enabled") is False:
            del fams[fid]
            continue
        fam = fams[fid]
        if "ratios" in spec:
            fam["ratios"] = [dict(r) for r in spec["ratios"]]
        for el, band in (spec.get("element_bands") or {}).items():
            cur = fam.setdefault("element_bands", {}).setdefault(el, {"min": 0.0, "max": 100.0})
            if "min" in band:
                cur["min"] = float(band["min"])
            if "max" in band:
                cur["max"] = float(band["max"])
            if "required" in band:
                cur["required"] = bool(band["required"])
        if "components" in spec or "low_prior_components" in spec:
            fam["components"] = list(spec.get("components", [])) + list(spec.get("low_prior_components", []))
            fam["low_prior_components"] = list(spec.get("low_prior_components", []))
    return data


def build_crin_families(rules: EffectiveRules) -> Dict[str, Any]:
    """Full material_families document with the overrides applied (deep copy)."""
    return _crin_families_cached(rules.checksum, rules.overrides_json)


def crin_particle_params(rules: EffectiveRules):
    from crin_engine.particle import CrinParticleParams, CLASS_INFO

    o = rules.overrides
    a = (o.get("abstention") or {}).get("crin") or {}
    fams = o.get("families") or {}
    disabled = {f for f, s in fams.items() if s.get("enabled") is False}
    enabled_classes = None
    if disabled:
        enabled_classes = frozenset(c for c, info in CLASS_INFO.items()
                                    if info.get("external") or info["family_code"] not in disabled)
    fam_comps = None
    if any("components" in s or "low_prior_components" in s for s in fams.values()):
        fam_comps = {f: (tuple(s.get("components", [])), tuple(s.get("low_prior_components", [])))
                     for f, s in fams.items() if "components" in s or "low_prior_components" in s}
    kwargs = {}
    if "location_prior_weight" in o:
        kwargs["location_prior_weight"] = float(o["location_prior_weight"])
    for k in ("identified_min_p", "identified_min_margin", "ambiguous_min_p", "ood_l1_pct"):
        if k in a:
            kwargs[k] = float(a[k])
    if not kwargs and enabled_classes is None and fam_comps is None:
        return None  # shipped code path, unchanged (protects 3.1)
    tiers = tuple((f, s, lp) for f, (s, lp) in sorted(fam_comps.items())) if fam_comps else None
    return CrinParticleParams(enabled_classes=enabled_classes, family_components=tiers, **kwargs)


# ---------------------------------------------------------------------------
# persistence
# ---------------------------------------------------------------------------
def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _event_model(workspace: str):
    if workspace == "cri":
        from apps.rules.models import CRIRuleChangeEvent
        return CRIRuleChangeEvent
    from apps.crin.models import CRINRuleChangeEvent
    return CRINRuleChangeEvent


def _actor(actor, user: str):
    from services.audit.identity import Actor

    if actor is not None:
        return actor
    return Actor(id=(user or "system")[:128], name=(user or "system")[:128], role="", verified=False)


def _record_change(workspace: str, action: str, row, previous_version, actor) -> None:
    """Append one rule change event (called inside the rule-set transaction)."""
    _event_model(workspace).objects.using(WORKSPACE_DB[workspace]).create(
        occurred_at=_now(), workspace=workspace, action=action, version=row.version,
        previous_version=previous_version, checksum=row.checksum, actor_id=actor.id[:128],
        actor_name=actor.name[:128], actor_role=actor.role[:128], actor_verified=bool(actor.verified),
    )


def list_changes(workspace: str, limit: int = 200) -> List[Dict[str, Any]]:
    """Rule change events of a workspace, newest first."""
    return [e.as_dict() for e in _event_model(workspace).objects.using(WORKSPACE_DB[workspace]).all()[:limit]]


def save_ruleset(workspace: str, payload: Dict[str, Any], user: str = "", name: str = "", notes: str = "",
                 is_reset: bool = False, actor=None) -> Dict[str, Any]:
    """Store a new active version. ``actor`` (services.audit.identity.Actor) is recorded in
    the change log; without it ``user`` is recorded as an unverified name."""
    from django.db import transaction
    from django.db.models import Max
    from apps.rules.schema import validate_overrides

    errors = validate_overrides(workspace, payload)
    if errors:
        raise RuleSetValidationError(errors)
    engine = payload.get("engine") or SHIPPED_ENGINE[workspace]
    overrides = {k: v for k, v in payload.items() if k != "engine"}
    Model, db = _model(workspace), WORKSPACE_DB[workspace]
    with transaction.atomic(using=db):
        prev = Model.objects.using(db).filter(is_active=True).first()
        nxt = (Model.objects.using(db).aggregate(m=Max("version"))["m"] or 0) + 1
        Model.objects.using(db).filter(is_active=True).update(is_active=False)
        row = Model.objects.using(db).create(
            version=nxt, name=name[:128], engine=engine, overrides_json=_canonical(overrides),
            checksum=ruleset_checksum(workspace, overrides, engine), defaults_checksum=defaults_checksum(workspace),
            is_active=True, is_reset=is_reset, parent_version=prev.version if prev else 0,
            created_at=_now(), created_by=(actor.name if actor is not None and actor.verified else user)[:128],
            notes=notes,
        )
        _record_change(workspace, "reset" if is_reset else "save", row, prev.version if prev else 0, _actor(actor, user))
    clear_caches()
    return _from_row(workspace, row).meta() | {"engine": engine}


def reset_ruleset(workspace: str, user: str = "", actor=None) -> Dict[str, Any]:
    return save_ruleset(workspace, {"engine": SHIPPED_ENGINE[workspace]}, user=user,
                        name="Reset to shipped defaults", is_reset=True, actor=actor)


def activate(workspace: str, version: int, user: str = "", actor=None) -> Dict[str, Any]:
    """Make an existing version active. Activating an older version than the active one is
    recorded as a rollback."""
    from django.db import transaction

    Model, db = _model(workspace), WORKSPACE_DB[workspace]
    with transaction.atomic(using=db):
        row = Model.objects.using(db).filter(version=version).first()
        if row is None:
            raise LookupError(f"{workspace} rule set version {version} does not exist")
        prev = Model.objects.using(db).filter(is_active=True).first()
        Model.objects.using(db).filter(is_active=True).exclude(pk=row.pk).update(is_active=False)
        if not row.is_active:
            row.is_active = True
            row.save(using=db, update_fields=["is_active"])
        prev_v = prev.version if prev else 0
        _record_change(workspace, "rollback" if row.version < prev_v else "activate", row, prev_v, _actor(actor, user))
    clear_caches()
    return _from_row(workspace, row).meta() | {"engine": row.engine}


def list_versions(workspace: str) -> List[Dict[str, Any]]:
    Model, db = _model(workspace), WORKSPACE_DB[workspace]
    try:
        rows = list(Model.objects.using(db).all().order_by("-version"))
    except Exception:
        rows = []
    return [{
        "version": r.version, "id": r.id, "name": r.name, "engine": r.engine, "isActive": r.is_active,
        "isReset": r.is_reset, "createdAt": r.created_at, "createdBy": r.created_by, "checksum": r.checksum,
        "parentVersion": r.parent_version, "overrides": r.get_overrides(), "notes": r.notes,
    } for r in rows]


def shipped_settings(workspace: str) -> Dict[str, Any]:
    """Defaults shown by the settings UI (family list, components, bands, thresholds)."""
    from apps.rules.schema import known_families

    fams = {}
    for fid, f in known_families(workspace).items():
        if workspace == "cri":
            from rule_engine.historic_particle import family_components

            bands = {el: {"min": round(float(s.get("band_wt", [0, 0])[0]), 3), "max": round(float(s.get("band_wt", [0, 0])[1]), 3),
                          "required": bool(s.get("required"))} for el, s in f.get("elements", {}).items()}
            comps = family_components().get(fid, [])
        else:
            bands = {el: {"min": b.get("min"), "max": b.get("max"), "required": bool(b.get("required", False))}
                     for el, b in f.get("element_bands", {}).items()}
            comps = list(f.get("components", []))
        fams[fid] = {"label": f.get("label", fid), "grade_hint": f.get("grade_hint", ""), "enabled": True,
                     "element_bands": bands, "components": comps, "low_prior_components": list(f.get("low_prior_components", [])),
                     "ratios": normalize_ratios(workspace, f.get("ratios"))}
    if workspace == "cri":
        from rule_engine.scoring import current_params

        p = current_params()
        abst = {"cri": {"min_compatibility": p.min_compatibility, "min_margin": p.min_margin, "min_evidence": p.min_evidence,
                        "component_min_compatibility": 0.3, "component_min_margin": 0.10}}
        extra = {"component_prior_weight": 0.75}
    else:
        from crin_engine import particle as P

        abst = {"crin": {"identified_min_p": 0.70, "identified_min_margin": 0.35, "ambiguous_min_p": 0.45,
                         "ood_l1_pct": P.OOD_L1_PCT}}
        extra = {"location_prior_weight": P.LOCATION_PRIOR_WEIGHT}
    from services.rules.labels import default_names
    comp_names = {cid: {"display_name": n} for cid, n in default_names(workspace)[1].items()}
    return {"engine": SHIPPED_ENGINE[workspace], "families": fams, "components": comp_names, "abstention": abst, **extra}


def effective_settings(workspace: str, rules: EffectiveRules) -> Dict[str, Any]:
    """Shipped settings with the rule set's sparse overrides merged in (for the UI diff)."""
    eff = copy.deepcopy(shipped_settings(workspace))
    o = rules.overrides
    eff["engine"] = rules.engine
    for fid, spec in (o.get("families") or {}).items():
        fam = eff["families"].get(fid)
        if fam is None:
            continue
        if "enabled" in spec:
            fam["enabled"] = bool(spec["enabled"])
        if spec.get("label"):
            fam["label"] = spec["label"]
        if "ratios" in spec:
            fam["ratios"] = copy.deepcopy(spec["ratios"])
        for el, band in (spec.get("element_bands") or {}).items():
            fam["element_bands"].setdefault(el, {"min": 0.0, "max": 100.0, "required": False}).update(band)
        if "components" in spec:
            fam["components"] = list(spec["components"])
        if "low_prior_components" in spec:
            fam["low_prior_components"] = list(spec["low_prior_components"])
    for cid, spec in (o.get("components") or {}).items():
        if cid in eff.get("components", {}) and spec.get("display_name"):
            eff["components"][cid]["display_name"] = spec["display_name"]
    for k in ("location_prior_weight", "component_prior_weight"):
        if k in o:
            eff[k] = o[k]
    for ws, block in (o.get("abstention") or {}).items():
        eff.setdefault("abstention", {}).setdefault(ws, {}).update(block)
    return eff
