"""
training/validate_rules.py
==========================
Validate the family and family x component rules against the analysts'
historic labels (design.md area E, requirements 2.10 - 2.13).

    python training/validate_rules.py --workspace both
    python training/validate_rules.py --workspace crin --extra-labels data/primary/CRIN_Spectra_Consolidation.csv
    python training/validate_rules.py --workspace crin --write-proposal
    python training/validate_rules.py --workspace crin --apply          # only after review (task 8.5)

Per family (E.2): support, precision, recall (complaint-grouped CV
predictions), hit_rate (share of particles inside every required band),
band_agreement per element with q05/q50/q95, suggested_band, action, evidence.
Per family x component (E.3): rank-weighted support, co-listing share,
first-listed share, historic vs current rank, analyst_confirmed_spec, action.

Label/chemistry mismatches (E.4) are flagged and excluded from every count.
Reads the knowledge files and historic data only; shipped files change only
under ``--apply`` and only if the CRIN CV floor still holds (E.5).
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import statistics
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from crin_engine.particle import FEATURES, SCALE_FLOOR, spectrum_features  # noqa: E402
from training.historic_metrics import fold_of  # noqa: E402

MIN_SUPPORT = 3          # rank-weighted historic cases for a component to be "supported"
MIN_SHARE = 0.05         # co-listing share needed to propose adding a component
MISMATCH_P = 0.80        # measured-class probability needed to flag a label/chemistry mismatch
BAND_AGREEMENT_MIN = 0.80
FOLDS = 5
HISTORIC = ROOT / "data" / "historic"
DOCS = ROOT / "docs"

#: Material groups: a component whose documented family sits in another group
#: than the measured material is a label/chemistry mismatch. Low-alloy steels
#: share one group because EDS cannot separate them (that is the point of
#: adding Injector Body to the Cr-Mn family, not of flagging it).
CRIN_GROUP = {
    "CRIN-F1a": "low_alloy_steel", "CRIN-F1b": "low_alloy_steel", "CRIN-F1c": "low_alloy_steel",
    "CRIN-F2": "low_alloy_steel", "CRIN-F4": "low_alloy_steel", "CRIN-F5": "low_alloy_steel",
    "CRIN-F6": "low_alloy_steel", "CRIN-F12": "low_alloy_steel", "CRIN-F3": "hss", "CRIN-F7": "stainless",
    "CRIN-F8": "copper", "CRIN-F9": "tin", "CRIN-F10": "polymer", "CRIN-F11": "fixture",
}
CRI_GROUP = {
    "F1a": "low_alloy_steel", "F1b": "low_alloy_steel", "F1c": "low_alloy_steel", "F2": "low_alloy_steel",
    "F3": "hss", "F4": "stainless", "F5": "nickel", "F6a": "copper", "F6b": "copper", "F7": "gold",
    "F8a": "zinc_coated_steel", "F8b": "zinc_coated_steel",
}


# ---------------------------------------------------------------------------
# workspace adapters
# ---------------------------------------------------------------------------
class Workspace:
    name = ""
    group: Dict[str, str] = {}

    def load(self): ...
    def families(self) -> Dict[str, Dict[str, Any]]: ...
    def component_doc_family(self) -> Dict[str, str]: ...
    def cv_predictions(self, sites, spectra) -> Dict[str, Dict[str, Any]]: ...
    def parse_label(self, text: str) -> List[str]: ...
    def predict_single(self, values: Dict[str, float], model) -> Dict[str, Any]: ...


class CRIN(Workspace):
    name = "crin"
    group = CRIN_GROUP

    def load(self):
        from training.evaluate_crin_historic import load
        return load()

    def families(self):
        data = json.loads((ROOT / "crin_engine/knowledge/material_families.json").read_text(encoding="utf-8"))["families"]
        out = {}
        for fid, f in data.items():
            bands = {el: {"min": b.get("min"), "max": b.get("max"), "required": bool(b.get("required", False))}
                     for el, b in f.get("element_bands", {}).items() if el in FEATURES}
            out[fid] = {"label": f.get("label", fid), "components": list(f.get("components", [])),
                        "low_prior": list(f.get("low_prior_components", [])), "bands": bands}
        return out

    def component_doc_family(self):
        comps = json.loads((ROOT / "crin_engine/knowledge/injector_components.json").read_text(encoding="utf-8"))
        comps = comps.get("components", comps)
        return {cid: c.get("family_id") or "" for cid, c in comps.items()}

    def cv_predictions(self, sites, spectra):
        from crin_engine import particle as P
        from training.build_crin_historic_model import fit

        out = {}
        for fold in range(FOLDS):
            train = [k for k, s in sites.items() if fold_of(s["report_id"], FOLDS) != fold]
            test = [k for k, s in sites.items() if fold_of(s["report_id"], FOLDS) == fold]
            model = fit(sites, spectra, train)
            for k in test:
                if not spectra.get(k):
                    continue
                r = P.predict_crin_particle([s["values"] for s in spectra[k]], sites[k]["location"], model=model)
                fam = r["family_code"] if r["decision"] in ("identified", "ambiguous") else "ABSTAIN"
                if r.get("is_external"):
                    fam = "EXTERNAL"
                out[k] = {"family": fam, "probability": float(r.get("probability") or 0.0), "decision": r["decision"],
                          "median": r.get("median_metal_basis", {})}
        self._model = fit(sites, spectra, list(sites))
        return out

    def parse_label(self, text):
        from crin_engine.historic_labels import parse_component_sources
        return [c["component_id"] for c in parse_component_sources(text)]

    def predict_single(self, values, model=None):
        from crin_engine import particle as P
        r = P.predict_crin_particle([values], None, model=model or self._model)
        fam = r["family_code"] if r["decision"] in ("identified", "ambiguous") else "ABSTAIN"
        return {"family": fam, "probability": float(r.get("probability") or 0.0)}


class CRI(Workspace):
    name = "cri"
    group = CRI_GROUP

    def load(self):
        from training.evaluate_cri_historic import load
        return load(include_holdout=False)

    def families(self):
        from rule_engine.historic_particle import family_components
        mats = json.loads((ROOT / "rule_engine/knowledge/materials.json").read_text(encoding="utf-8"))["families"]
        fc = family_components()
        out = {}
        for fid, f in mats.items():
            bands = {el: {"min": s.get("band_wt", [0, 0])[0], "max": s.get("band_wt", [0, 0])[1],
                          "required": bool(s.get("required"))} for el, s in f.get("elements", {}).items() if el in FEATURES}
            out[fid] = {"label": f.get("label", fid), "components": list(fc.get(fid, [])), "low_prior": [], "bands": bands}
        return out

    def component_doc_family(self):
        data = json.loads((ROOT / "rule_engine/knowledge/component_fingerprints.json").read_text(encoding="utf-8"))
        data = data.get("components", data)
        return {cid: (fp.get("family_ids") or [""])[0] for cid, fp in data.items()}

    def cv_predictions(self, sites, spectra):
        from rule_engine import historic_particle as HP
        from training.build_cri_historic_model import fit

        out = {}
        for fold in range(FOLDS):
            train = [k for k, s in sites.items() if fold_of(s["report_id"], FOLDS) != fold]
            test = [k for k, s in sites.items() if fold_of(s["report_id"], FOLDS) == fold]
            model = fit(sites, spectra, train)
            for k in test:
                if not spectra.get(k):
                    continue
                r = HP.predict_cri_particle([s["values"] for s in spectra[k]], sites[k].get("location"), model=model)
                out[k] = {"family": r["family_code"], "probability": float(r.get("probability") or 0.0),
                          "decision": r["decision"], "median": r.get("median_metal_basis", {})}
        self._model = fit(sites, spectra, list(sites))
        return out

    def parse_label(self, text):
        from rule_engine.historic_labels import parse_cri_component_sources
        return parse_cri_component_sources(text)["components"]

    def predict_single(self, values, model=None):
        from rule_engine import historic_particle as HP
        r = HP.predict_cri_particle([values], None, model=model or self._model)
        return {"family": r["family_code"], "probability": float(r.get("probability") or 0.0)}


# ---------------------------------------------------------------------------
# statistics
# ---------------------------------------------------------------------------
def _q(vals: List[float], q: float) -> float:
    s = sorted(vals)
    if not s:
        return 0.0
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(len(s) - 1, lo + 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def particle_median(spectra_rows: List[dict]) -> Dict[str, float]:
    xs = [f["x"] for f in (spectrum_features(r["values"]) for r in spectra_rows) if f["type"] == "metallic"]
    if not xs:
        return {}
    return {el: statistics.median(x.get(el, 0.0) for x in xs) for el in FEATURES}


def flag_sites(ws: Workspace, sites, spectra, cv) -> Dict[str, Dict[str, Any]]:
    """E.4: first analyst component's documented material group differs from the measured group."""
    doc = ws.component_doc_family()
    flagged = {}
    for k, s in sites.items():
        comps = [c for c in (s.get("components") or "").split("|") if c]
        pred = cv.get(k)
        if not comps or not pred or pred["probability"] < MISMATCH_P or pred["family"] in ("ABSTAIN", "EXTERNAL"):
            continue
        exp_family = doc.get(comps[0], "")
        exp_g, got_g = ws.group.get(exp_family), ws.group.get(pred["family"])
        if exp_g and got_g and exp_g != got_g:
            flagged[k] = {"row_ref": k, "workspace": ws.name, "flag": "label_chemistry_mismatch",
                          "analyst_component": comps[0], "expected_family": exp_family, "measured_family": pred["family"],
                          "probability": round(pred["probability"], 3), "report_id": s["report_id"]}
    return flagged


def flag_extra_label_rows(ws: Workspace, path: Path) -> List[Dict[str, Any]]:
    """Flag-only analysis of component-labelled spectrum rows (CRIN_Spectra_Consolidation.csv)."""
    doc = ws.component_doc_family()
    non_metal = {"C", "O", "N", "F", "Cl", "Br", "Na", "K", "Ca", "Mg", "Rb"}
    out = []
    with open(path, encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            name = (row.get("ComponentName") or "").strip()
            ids = ws.parse_label(name)
            if not ids:
                continue
            vals = {}
            for k, v in row.items():
                if k and len(k) <= 2 and k[0].isupper():
                    try:
                        f = float(v)
                    except (TypeError, ValueError):
                        continue
                    if f > 0:
                        vals[k] = f
            if not vals:
                continue
            exp = doc.get(ids[0], "")
            pred = ws.predict_single(vals)
            exp_g, got_g = ws.group.get(exp), ws.group.get(pred["family"])
            # direct chemistry check as well: W+Mo at HSS level is never bearing/spring steel
            tot = sum(v for e, v in vals.items() if e not in non_metal) or 1.0
            hss = 100 * vals.get("W", 0) / tot >= 3 and 100 * vals.get("Mo", 0) / tot >= 3
            mismatch = (exp_g and got_g and exp_g != got_g and pred["probability"] >= MISMATCH_P) or (hss and exp_g not in ("hss", None))
            if mismatch:
                out.append({"row_ref": f"{path.name}:{row.get('Sr No')}", "workspace": ws.name, "flag": "label_chemistry_mismatch",
                            "analyst_component": ids[0], "label_text": name, "expected_family": exp,
                            "measured_family": "HSS (W+Mo >= 3 wt% each)" if hss and got_g != "hss" else pred["family"],
                            "probability": round(pred["probability"], 3), "report_id": row.get("Complaint No."),
                            "site": row.get("Site"), "spectrum": row.get("Spectrum")})
    return out


# ---------------------------------------------------------------------------
def validate(ws: Workspace, extra_labels: Optional[Path] = None) -> Dict[str, Any]:
    sites, spectra = ws.load()
    sites = {k: s for k, s in sites.items() if spectra.get(k)}
    cv = ws.cv_predictions(sites, spectra)
    flagged = flag_sites(ws, sites, spectra, cv)
    families = ws.families()
    doc = ws.component_doc_family()
    medians = {k: (cv[k]["median"] or particle_median(spectra[k])) for k in sites}
    medians = {k: (particle_median(spectra[k])) for k in sites}

    fam_rows, comp_rows, proposal = [], [], {}
    pred_counts = Counter(v["family"] for k, v in cv.items() if k not in flagged)
    for fid, f in families.items():
        members = [k for k, s in sites.items() if s.get("family_code") == fid and k not in flagged]
        tp = sum(1 for k in members if cv.get(k, {}).get("family") == fid)
        predicted = pred_counts.get(fid, 0)
        tp_pred = sum(1 for k, v in cv.items() if k not in flagged and v["family"] == fid and sites[k].get("family_code") == fid)
        bands = f["bands"]
        required = {el for el, b in bands.items() if b["required"]} or {el for el, b in bands.items() if (b["min"] or 0) >= 0.3}
        agreement, in_all = {}, 0
        for el, b in bands.items():
            vals = [medians[k].get(el, 0.0) for k in members if medians.get(k)]
            if not vals:
                continue
            lo, hi = float(b["min"] or 0), float(b["max"] if b["max"] is not None else 100)
            share = sum(1 for v in vals if lo - 1e-9 <= v <= hi + 1e-9) / len(vals)
            agreement[el] = {"share_inside": round(share, 3), "band": [lo, hi], "q05": round(_q(vals, .05), 3),
                             "q50": round(_q(vals, .5), 3), "q95": round(_q(vals, .95), 3), "n": len(vals)}
        for k in members:
            m = medians.get(k)
            if m and all(float(bands[el]["min"] or 0) - 1e-9 <= m.get(el, 0.0) <= float(bands[el]["max"] if bands[el]["max"] is not None else 100) + 1e-9
                         for el in required if el in bands):
                in_all += 1
        suggested = {}
        if len(members) >= MIN_SUPPORT:
            for el, a in agreement.items():
                if a["share_inside"] < BAND_AGREEMENT_MIN:
                    sig = SCALE_FLOOR.get(el, 0.2)
                    suggested[el] = {"min": round(max(0.0, a["q05"] - sig), 3), "max": round(a["q95"] + sig, 3)}
        # --- components -----------------------------------------------------
        labelled = [k for k in members if sites[k].get("components")]
        support, listed_n, first_n = Counter(), Counter(), Counter()
        examples: Dict[str, List[str]] = defaultdict(list)
        for k in labelled:
            comps = [c for c in sites[k]["components"].split("|") if c]
            for rank, c in enumerate(comps):
                support[c] += 1.0 / (1.0 + 0.6 * rank)
                listed_n[c] += 1
                if rank == 0:
                    first_n[c] += 1
                if sites[k]["report_id"] not in examples[c] and len(examples[c]) < 5:
                    examples[c].append(sites[k]["report_id"])
        n_lab = len(labelled)
        current = f["components"] + [c for c in f["low_prior"] if c not in f["components"]]
        hist_order = [c for c, _ in support.most_common()]
        supported, low_prior = [], []
        for c in current:
            confirmed = (doc.get(c) == fid)
            sup = support.get(c, 0.0)
            (supported if (sup >= MIN_SUPPORT or confirmed) else low_prior).append(c)
        added = [c for c in hist_order if c not in current and support[c] >= MIN_SUPPORT and listed_n[c] / max(1, n_lab) >= MIN_SHARE]
        supported_all = sorted(supported + added, key=lambda c: (-support.get(c, 0.0), current.index(c) if c in current else 99))
        order_changed = [c for c in supported_all if c in current] != [c for c in current if c in supported]
        for c in sorted(set(current) | set(added), key=lambda c: (-support.get(c, 0.0), c)):
            confirmed = (doc.get(c) == fid)
            if c in added:
                action = "added"
            elif c in low_prior:
                action = "pruned -> low-prior tier"
            else:
                action = "kept"
            comp_rows.append({
                "workspace": ws.name, "family": fid, "component": c, "listed_in_family": c in current,
                "support": round(support.get(c, 0.0), 3), "co_listing_share": round(listed_n[c] / n_lab, 3) if n_lab else 0.0,
                "first_listed_share": round(first_n[c] / n_lab, 3) if n_lab else 0.0,
                "historic_rank": (hist_order.index(c) + 1) if c in hist_order else None,
                "current_rank": (current.index(c) + 1) if c in current else None,
                "analyst_confirmed_spec": confirmed, "action": action, "n_family_particles_labelled": n_lab,
                "evidence": {"particles_listing": listed_n[c], "first_listed": first_n[c], "complaints": examples.get(c, [])},
            })
        fam_action = "kept"
        if suggested:
            fam_action = "corrected (band)"
        if added or low_prior:
            fam_action = (fam_action + "; " if fam_action != "kept" else "") + ("corrected (components)")
        elif order_changed and fam_action == "kept":
            fam_action = "corrected (order)"
        if not members:
            fam_action = "kept (no historic particles)"
        fam_rows.append({
            "workspace": ws.name, "family": fid, "label": f["label"], "support": len(members),
            "n_component_labelled": n_lab,
            "precision": round(tp_pred / predicted, 3) if predicted else None,
            "recall": round(tp / len(members), 3) if members else None,
            "hit_rate": round(in_all / len(members), 3) if members else None,
            "band_agreement": agreement, "suggested_band": suggested, "action": fam_action,
            "evidence": {"particles": len(members), "predicted": predicted,
                         "complaints": sorted({sites[k]["report_id"] for k in members})[:5]},
        })
        if supported_all != [c for c in current if c in supported] or low_prior or added or suggested:
            proposal[fid] = {"components": supported_all, "low_prior_components": low_prior,
                             "component_priors": {c: round(support.get(c, 0.0), 3) for c in supported_all + low_prior},
                             **({"element_bands": suggested} if suggested else {})}

    flagged_rows = list(flagged.values())
    if extra_labels and Path(extra_labels).exists():
        flagged_rows += flag_extra_label_rows(ws, Path(extra_labels))
    return {
        "workspace": ws.name, "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "constants": {"MIN_SUPPORT": MIN_SUPPORT, "MIN_SHARE": MIN_SHARE, "MISMATCH_P": MISMATCH_P, "folds": FOLDS},
        "families": fam_rows, "components": comp_rows, "flagged_rows": flagged_rows,
        "proposal": proposal, "n_particles": len(sites), "n_flagged_particles": len(flagged),
    }


def write_markdown(rep: Dict[str, Any], path: Path) -> None:
    L = [f"# Rule validation — {rep['workspace'].upper()}", "",
         f"Generated {rep['generated_at']}. {rep['n_particles']} particles with spectra; "
         f"{rep['n_flagged_particles']} label/chemistry mismatches excluded from the counts; "
         f"{len(rep['flagged_rows'])} rows flagged in total. Constants: {rep['constants']}.", "",
         "## Families", "",
         "| Family | Label | Support | Precision | Recall | Hit rate | Action | Suggested bands |", "|---|---|---|---|---|---|---|---|"]
    for r in rep["families"]:
        sb = "; ".join(f"{el} {b['min']}–{b['max']}" for el, b in r["suggested_band"].items()) or "–"
        L.append(f"| {r['family']} | {r['label']} | {r['support']} | {r['precision']} | {r['recall']} | {r['hit_rate']} | {r['action']} | {sb} |")
    L += ["", "## Family × component", "",
          "| Family | Component | In list | Support | Co-listing | First-listed | Hist. rank | Cur. rank | Spec-confirmed | Action |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rep["components"]:
        if r["support"] or r["listed_in_family"]:
            L.append(f"| {r['family']} | {r['component']} | {'yes' if r['listed_in_family'] else 'no'} | {r['support']} | "
                     f"{r['co_listing_share']} | {r['first_listed_share']} | {r['historic_rank'] or '–'} | {r['current_rank'] or '–'} | "
                     f"{'yes' if r['analyst_confirmed_spec'] else 'no'} | {r['action']} |")
    L += ["", "## Flagged label / chemistry mismatches (excluded from pruning evidence)", ""]
    for r in rep["flagged_rows"][:60]:
        L.append(f"- `{r['row_ref']}` ({r.get('report_id')}): analyst component **{r['analyst_component']}** "
                 f"(documented {r['expected_family']}) but measured {r['measured_family']} (p={r['probability']})")
    if len(rep["flagged_rows"]) > 60:
        L.append(f"- … {len(rep['flagged_rows']) - 60} more in the JSON report")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# proposals and --apply
# ---------------------------------------------------------------------------
PROPOSAL_FILES = {"crin": ROOT / "crin_engine/knowledge/family_corrections.proposed.json",
                  "cri": ROOT / "rule_engine/knowledge/family_corrections.proposed.json"}


def write_proposal(rep: Dict[str, Any]) -> Path:
    p = PROPOSAL_FILES[rep["workspace"]]
    p.write_text(json.dumps({"workspace": rep["workspace"], "generated_at": rep["generated_at"],
                             "status": "PROPOSED - not applied; review, then run --apply",
                             "families": rep["proposal"]}, indent=1), encoding="utf-8")
    return p


CRIN_FLOOR = {"family_acc": 0.896, "comp_hit@1": 0.8696, "comp_hit@3": 0.9231, "comp_first@1": 0.8395}
METRICS = tuple(CRIN_FLOOR)
KNOWLEDGE_FILES = {"crin": ROOT / "crin_engine/knowledge/material_families.json",
                   "cri": ROOT / "rule_engine/knowledge/materials.json"}


def merge_proposal(doc: Dict[str, Any], proposal: Dict[str, Any], names: Optional[Dict[str, str]] = None,
                   approved: Optional[List[str]] = None) -> Tuple[Dict[str, Any], List[str]]:
    """Merge one approved proposal into a knowledge document (pure; returns a new doc and the families touched).

    Applies tiers, order and priors. ``element_bands`` are applied only when the
    proposal's ``approved.element_bands`` is true (task 8.5: they are not).
    ``names`` maps component ids to the names the document lists (CRI uses
    display names; CRIN uses ids). Components are never deleted: ``components``
    is the supported tier in order followed by the low-prior tier.
    """
    out = json.loads(json.dumps(doc))
    bands_ok = bool((proposal.get("approved") or {}).get("element_bands", False))
    name = (lambda c: names.get(c, c)) if names else (lambda c: c)
    touched = []
    for fid, p in proposal.get("families", {}).items():
        if approved and fid not in approved:
            continue
        fam = out["families"].get(fid)
        if fam is None:
            continue
        sup = [name(c) for c in p["components"]]
        low = [name(c) for c in p.get("low_prior_components", []) if name(c) not in sup]
        fam["components"] = sup + low
        fam["low_prior_components"] = low
        fam["component_priors"] = {name(c): v for c, v in p.get("component_priors", {}).items()}
        if bands_ok:
            for el, b in (p.get("element_bands") or {}).items():
                if "elements" in fam:
                    spec = fam["elements"].setdefault(el, {})
                    spec["band_wt"] = [b["min"], b["max"]]
                else:
                    fam.setdefault("element_bands", {}).setdefault(el, {}).update(b)
        touched.append(fid)
    return out, touched


def guard_breaches(crin_cv: Dict[str, float], cri_before: Dict[str, float], cri_after: Dict[str, float]) -> Dict[str, Any]:
    """Metrics that fail the CRIN floor or fall below the CRI pre-merge value (empty dict = guard passes)."""
    bad: Dict[str, Any] = {}
    for k, floor in CRIN_FLOOR.items():
        if crin_cv[k] < floor:
            bad[f"crin.{k}"] = {"value": crin_cv[k], "required": floor}
    for k in METRICS:
        if cri_after[k] < cri_before[k]:
            bad[f"cri.{k}"] = {"value": cri_after[k], "required": cri_before[k]}
    return bad


def _reload_caches() -> None:
    from crin_engine import reference_loader as RL, particle as P
    from rule_engine import historic_particle as HP

    RL.load_crin_material_families(force_reload=True)
    P._family_components.cache_clear()
    HP._materials.cache_clear()
    HP.family_components.cache_clear()


def _cv_both() -> Tuple[Dict[str, float], Dict[str, float]]:
    from training import build_cri_historic_model as BCRI, build_crin_historic_model as BCRIN
    from training import evaluate_cri_historic as ECRI, evaluate_crin_historic as ECRIN

    s, sp = ECRIN.load()
    crin = BCRIN.cross_validate(s, sp, FOLDS)
    s, sp = ECRI.load(include_holdout=False)
    cri = BCRI.cross_validate(s, sp, FOLDS)
    return {k: crin[k] for k in METRICS}, {k: cri[k] for k in METRICS}


def apply_proposals(approved: Optional[List[str]] = None, dry_run: bool = False,
                    workspaces: Tuple[str, ...] = ("crin", "cri")) -> Dict[str, Any]:
    """Merge the approved CRIN and CRI proposals; refuse unless the CV guard holds.

    Both knowledge files are backed up (timestamped ``.bak``) before writing.
    The merge is written, CV is run on it, and on any guard breach (or error)
    the originals are restored byte for byte. ``dry_run`` always restores.
    """
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    docs, originals, touched, backups = {}, {}, {}, {}
    for ws in workspaces:
        prop = json.loads(PROPOSAL_FILES[ws].read_text(encoding="utf-8"))
        originals[ws] = KNOWLEDGE_FILES[ws].read_text(encoding="utf-8")
        names = None
        if ws == "cri":
            from rule_engine.historic_particle import component_names
            names = component_names()
        docs[ws], touched[ws] = merge_proposal(json.loads(originals[ws]), prop, names, approved)
    _reload_caches()
    _, cri_before = _cv_both()
    for ws in workspaces:
        backups[ws] = KNOWLEDGE_FILES[ws].with_suffix(f".json.{ts}.bak")
        shutil.copy2(KNOWLEDGE_FILES[ws], backups[ws])
        KNOWLEDGE_FILES[ws].write_text(json.dumps(docs[ws], indent=2, ensure_ascii=False), encoding="utf-8")

    def restore():
        for ws in workspaces:
            KNOWLEDGE_FILES[ws].write_text(originals[ws], encoding="utf-8")
        _reload_caches()

    try:
        _reload_caches()
        from rule_engine.validator import validate_knowledge_base
        kb = validate_knowledge_base(docs["cri"]) if "cri" in docs else {"is_valid": True, "issues": []}
        crin_cv, cri_after = _cv_both()
        bad = guard_breaches(crin_cv, cri_before, cri_after)
        if not kb["is_valid"]:
            bad["cri.schema"] = kb["issues"]
    except Exception:
        restore()
        raise
    report = {"families": touched, "backups": {k: str(v) for k, v in backups.items()},
              "crin_cv": crin_cv, "crin_floor": CRIN_FLOOR, "cri_cv_before": cri_before, "cri_cv_after": cri_after}
    if bad or dry_run:
        restore()
        for b in backups.values():
            b.unlink(missing_ok=True)
        return {"applied": False, "dry_run": dry_run, "breaches": bad, **report}
    return {"applied": True, **report}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workspace", default="both", choices=["cri", "crin", "both"])
    ap.add_argument("--extra-labels", help="component-labelled spectra CSV, used for mismatch flagging only")
    ap.add_argument("--write-proposal", action="store_true")
    ap.add_argument("--apply", action="store_true", help="apply the approved CRIN and CRI proposals (CV-gated)")
    ap.add_argument("--dry-run", action="store_true", help="with --apply: evaluate the merge, then restore the file")
    ap.add_argument("--families", nargs="*", help="with --apply: only these approved families")
    a = ap.parse_args(argv)
    if a.apply:
        res = apply_proposals(a.families, dry_run=a.dry_run)
        print(json.dumps(res, indent=1))
        return 0 if res.get("applied") else 1
    extra = a.extra_labels or str(ROOT / "data/primary/CRIN_Spectra_Consolidation.csv")
    for name in (["cri", "crin"] if a.workspace == "both" else [a.workspace]):
        ws = CRI() if name == "cri" else CRIN()
        rep = validate(ws, Path(extra) if name == "crin" else None)
        (HISTORIC / f"rule_validation_{name}.json").write_text(json.dumps(rep, indent=1, ensure_ascii=False), encoding="utf-8")
        write_markdown(rep, DOCS / f"rule_validation_{name}.md")
        if a.write_proposal:
            print("proposal:", write_proposal(rep))
        print(name, "families", len(rep["families"]), "component rows", len(rep["components"]),
              "flagged", len(rep["flagged_rows"]), "proposed families", sorted(rep["proposal"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
