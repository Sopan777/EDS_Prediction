"""
training/cri_engine_compare.py
==============================
B.3 engine comparison for CRI: ``rule_engine`` vs ``historic_model`` vs
``combined`` on the same complaint-grouped folds and on the raw-report
hold-out. Called by ``training/evaluate_cri_historic.py --compare``.

* historic_model: rule_engine/historic_particle.py fitted on the training
  folds' complaints only.
* combined: the rule-engine family decision is kept; candidates are the
  rule-engine components that pass the fingerprint gate (compatibility >=
  MIN_COMPATIBILITY = 0.15); score = alpha * historic_share + (1 - alpha) *
  compatibility. alpha is chosen from {0, 0.25, 0.5, 0.75} by an inner
  complaint-grouped CV on the training folds only (nested), so the test fold
  never influences it.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from rule_engine import historic_particle as HP
from rule_engine.scoring import MIN_COMPATIBILITY
from training.historic_metrics import fold_of, score_records

ALPHAS = (0.0, 0.25, 0.5, 0.75)
WEAK_COMPONENTS = ("CRI_INJECTOR_BODY", "ARMATURE_PLATE", "ARMATURE_GUIDE", "VFK_SHIM")


def _fit(sites: Dict[str, dict], spectra: Dict[str, List[dict]], keys) -> Dict:
    keys = list(keys)
    return HP.fit_model([r for k in keys for r in spectra.get(k, [])], [sites[k] for k in keys])


def _historic_pred(model, sp, site) -> Tuple[str, List[str], dict]:
    res = HP.predict_cri_particle([r["values"] for r in sp], _location(site), model=model)
    return res["family_code"], [c["component_id"] for c in res["components"]], res


def combined_components(rule_rec: dict, model: Dict, location: str, alpha: float,
                        hist_family: Optional[str] = None) -> List[Tuple[str, float, str]]:
    """Re-rank the rule engine's components; returns [(component_id, score, basis)]."""
    compat = rule_rec.get("component_compat") or {}
    gated = {c: v for c, v in compat.items() if v >= MIN_COMPATIBILITY} or dict(compat)
    fam = rule_rec["pred_family"] if rule_rec["pred_family"] not in ("ABSTAIN", "") else (hist_family or "")
    shares = HP.component_shares(model, fam, location) if fam and fam not in ("ABSTAIN", "EXTERNAL") else {}
    scored = []
    for c, v in gated.items():
        s = shares.get(c, {}).get("share", 0.0)
        basis = "historic analyst reports + fingerprint" if s > 0 else "fingerprint only (no historic cases)"
        scored.append((c, alpha * s + (1 - alpha) * v, basis))
    scored.sort(key=lambda t: -t[1])
    return scored


def _location(site: dict) -> str:
    return site.get("location") or "OTHER"


def _eval_alpha(sites, spectra, rule_by_key, keys, k_inner: int = 3) -> float:
    """Inner grouped CV on ``keys`` only; returns the alpha with the best hit@3 (then hit@1)."""
    keys = [x for x in keys if sites[x].get("components")]
    if not keys:
        return 0.0
    tally = {a: [0, 0] for a in ALPHAS}
    for f in range(k_inner):
        test = [x for x in keys if fold_of(sites[x]["report_id"] + "#inner", k_inner) == f]
        train = [x for x in sites if x not in set(test) and x in rule_by_key]
        if not test:
            continue
        model = _fit(sites, spectra, train)
        for x in test:
            truth = [c for c in sites[x]["components"].split("|") if c]
            hist_fam, _, _ = _historic_pred(model, spectra[x], sites[x])
            for a in ALPHAS:
                ranked = [c for c, _, _ in combined_components(rule_by_key[x], model, _location(sites[x]), a, hist_fam)]
                tally[a][0] += any(c in truth for c in ranked[:3])
                tally[a][1] += bool(ranked[:1]) and ranked[0] in truth
    return max(ALPHAS, key=lambda a: (tally[a][0], tally[a][1], -a))


def compare_engines(cv_sites, ho_sites, spectra, k, base_cv, base_ho, ruleset_file=None) -> Dict[str, Any]:
    rule_by_key = {r["site_key"]: r for r in base_cv + base_ho}
    sites_all = {**cv_sites, **ho_sites}
    hist_recs, comb_recs, fb_recs, alphas = [], [], [], Counter()
    for fold in range(k):
        test = [x for x, s in cv_sites.items() if fold_of(s["report_id"], k) == fold and x in rule_by_key]
        train = [x for x, s in cv_sites.items() if fold_of(s["report_id"], k) != fold]
        if not test:
            continue
        model = _fit(cv_sites, spectra, train)
        alpha = _eval_alpha(cv_sites, spectra, rule_by_key, [x for x in train if x in rule_by_key])
        alphas[alpha] += 1
        for x in test:
            site = cv_sites[x]
            hist_fam, hist_comps, res = _historic_pred(model, spectra[x], site)
            base = rule_by_key[x]
            hist_recs.append({**base, "pred_family": hist_fam, "pred_components": hist_comps,
                              "pred_decision": res["decision"], "pred_confidence": res["confidence"]})
            fb = hist_recs[-1]
            if hist_fam in ("ABSTAIN", "") and base["pred_family"] != "ABSTAIN":  # historic abstains: rule-engine headline
                fb = {**fb, "pred_family": base["pred_family"], "pred_components": base["pred_components"]}
            fb_recs.append(fb)
            ranked = combined_components(base, model, _location(site), alpha, hist_fam)
            comb_recs.append({**base, "pred_components": [c for c, _, _ in ranked][:6],
                              "alpha": alpha, "basis": {c: b for c, _, b in ranked[:6]}})

    # hold-out: fit on every CV complaint, alpha by CV over all of them
    model_all = _fit(cv_sites, spectra, list(cv_sites))
    alpha_all = _eval_alpha(cv_sites, spectra, rule_by_key, [x for x in cv_sites if x in rule_by_key], k_inner=k)
    hist_ho, comb_ho = [], []
    for x, site in ho_sites.items():
        if x not in rule_by_key:
            continue
        hist_fam, hist_comps, res = _historic_pred(model_all, spectra[x], site)
        base = rule_by_key[x]
        hist_ho.append({**base, "pred_family": hist_fam, "pred_components": hist_comps})
        ranked = combined_components(base, model_all, _location(site), alpha_all, hist_fam)
        comb_ho.append({**base, "pred_components": [c for c, _, _ in ranked][:6], "alpha": alpha_all})

    def block(recs, name):
        res = score_records(recs, name)
        res["split"] = "complaint_grouped"
        res["n_particles"] = len(recs)
        return res

    comparison = {
        "rule_engine": block(base_cv, "rule_engine"),
        "historic_model": block(hist_recs, "historic_model"),
        "combined": block(comb_recs, "combined") | {"alpha_per_fold": dict(alphas)},
        "historic_with_fallback": block(fb_recs, "historic_with_fallback"),
    }
    holdout = {
        "rule_engine": block(base_ho, "rule_engine"),
        "historic_model": block(hist_ho, "historic_model"),
        "combined": block(comb_ho, "combined") | {"alpha": alpha_all},
    }
    decision = b3_decision(comparison)
    return {
        "comparison": comparison,
        "comparison_holdout": holdout,
        "b3_acceptance": decision,
        "chosen_alpha_all_data": alpha_all,
        "records": {"rule_engine": base_cv + base_ho, "historic_model": hist_recs + hist_ho,
                    "combined": comb_recs + comb_ho},
    }


def b3_decision(comparison: Dict[str, Any], target_hit3: float = 0.95) -> Dict[str, Any]:
    base = comparison["rule_engine"]
    comb = comparison["combined"]
    rows, ok_weak = {}, True
    for c in WEAK_COMPONENTS:
        b = base["per_component_recall"].get(c, "insufficient data (n=0)")
        f = comb["per_component_recall"].get(c, "insufficient data (n=0)")
        if isinstance(f, str):
            rows[c] = {"baseline": b, "combined": f, "pass": True, "note": "insufficient data"}
            continue
        b3 = b["hit@3"] if isinstance(b, dict) else 0.0
        passed = f["hit@3"] > b3
        ok_weak &= passed
        rows[c] = {"baseline": b, "combined": f, "pass": passed}
    overall_ok = comb["comp_hit@3"] >= target_hit3 and comb["comp_hit@3"] >= base["comp_hit@3"]
    hf = comparison.get("historic_with_fallback")
    hf_rows, hf_ok = {}, False
    if hf:
        hf_ok = hf["family_acc"] > base["family_acc"] and hf["comp_hit@3"] > base["comp_hit@3"]
        for c in WEAK_COMPONENTS:
            b = base["per_component_recall"].get(c, "insufficient data (n=0)")
            f = hf["per_component_recall"].get(c, "insufficient data (n=0)")
            if isinstance(f, str):
                hf_rows[c] = {"baseline": b, "historic_with_fallback": f, "pass": True, "note": "insufficient data"}
                continue
            passed = f["hit@3"] > (b["hit@3"] if isinstance(b, dict) else 0.0)
            hf_ok &= passed
            hf_rows[c] = {"baseline": b, "historic_with_fallback": f, "pass": passed}
    return {
        "historic_with_fallback": {"weak_components": hf_rows,
                                   "family_acc": [base["family_acc"], hf["family_acc"]] if hf else None,
                                   "comp_hit@3": [base["comp_hit@3"], hf["comp_hit@3"]] if hf else None,
                                   "accept_as_default": bool(hf_ok)},
        "accept_historic_with_fallback_as_default": bool(hf_ok),
        "weak_components": rows,
        "overall_hit@3": {"baseline": base["comp_hit@3"], "combined": comb["comp_hit@3"], "target": target_hit3},
        "weak_rule_pass": ok_weak,
        "overall_rule_pass": overall_ok,
        "accept_combined_as_default": bool(ok_weak and overall_ok),
    }
