"""
training/historic_metrics.py
============================
Metric and fold code shared by the CRI and CRIN historic evaluations
(design.md A.4). ``score()`` and ``family_correct()`` were moved here
unchanged from ``training/evaluate_crin_historic.py``, which re-exports them,
so the CRIN numbers and imports are unchanged.

Splits are complaint-grouped: ``fold_of(report_id, k) = md5(report_id) % k``
(the function used by ``training/build_crin_historic_model.py``). Every
particle of one complaint is in the same fold.
"""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from typing import Callable, Dict, Iterable, List, Tuple

NON_INJECTOR_FAMILIES = {"EXTERNAL"}
#: Components with fewer labelled particles than this in the evaluation set
#: get no accuracy figure, only "insufficient data (n=...)".
MIN_EVAL_SUPPORT = 5


def fold_of(report_id: str, k: int) -> int:
    return int(hashlib.md5(report_id.encode("utf-8")).hexdigest(), 16) % k


def assign_folds(report_ids: Iterable[str], k: int) -> Dict[str, int]:
    return {rid: fold_of(rid, k) for rid in set(report_ids)}


def split_sites(sites: Dict[str, dict], fold: int, k: int) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """(train, test) for one fold; grouped by ``report_id``."""
    train, test = {}, {}
    for key, s in sites.items():
        (test if fold_of(s["report_id"], k) == fold else train)[key] = s
    return train, test


def family_correct(pred: str, truth: str) -> bool:
    if truth in NON_INJECTOR_FAMILIES:
        return pred in ("ABSTAIN", "EXTERNAL")
    if truth == "CRIN-F10":
        return pred in ("CRIN-F10", "ABSTAIN")
    return pred == truth


def score(fn, sites, spectra, engine="custom", report_filter=None):
    fam_n = fam_ok = 0
    abstain = 0
    comp_n = hit1 = hit3 = first1 = 0
    confusion = Counter()
    per_family = defaultdict(lambda: [0, 0])
    per_comp = defaultdict(lambda: [0, 0])
    for key, site in sites.items():
        if report_filter and not report_filter(site):
            continue
        sp = spectra.get(key, [])
        if not sp:
            continue
        fam, comps = fn(sp, site["location"])
        truth_fam = site["family_code"]
        if truth_fam:
            fam_n += 1
            abstain += fam == "ABSTAIN" and truth_fam not in NON_INJECTOR_FAMILIES
            ok = family_correct(fam, truth_fam)
            fam_ok += ok
            per_family[truth_fam][0] += 1
            per_family[truth_fam][1] += ok
            confusion[(truth_fam, fam)] += 1
        truth_comps = [c for c in site["components"].split("|") if c]
        if truth_comps:
            comp_n += 1
            h1 = bool(comps[:1]) and comps[0] in truth_comps
            h3 = any(c in truth_comps for c in comps[:3])
            hit1 += h1
            hit3 += h3
            first1 += bool(comps[:1]) and comps[0] == truth_comps[0]
            per_comp[truth_comps[0]][0] += 1
            per_comp[truth_comps[0]][1] += h1
    return {
        "engine": engine,
        "particles_family_labelled": fam_n,
        "family_acc": round(fam_ok / max(1, fam_n), 4),
        "family_abstain_rate": round(abstain / max(1, fam_n), 4),
        "particles_component_labelled": comp_n,
        "comp_hit@1": round(hit1 / max(1, comp_n), 4),
        "comp_hit@3": round(hit3 / max(1, comp_n), 4),
        "comp_first@1": round(first1 / max(1, comp_n), 4),
        "per_family": {k: f"{v[1]}/{v[0]}" for k, v in sorted(per_family.items())},
        "per_first_component": {k: f"{v[1]}/{v[0]}" for k, v in sorted(per_comp.items(), key=lambda x: -x[1][0])},
        "confusion_top": [[t, p, n] for (t, p), n in confusion.most_common(25) if t != p],
    }


# ---------------------------------------------------------------------------
# Additions for the CRI harness (the CRIN path above is unchanged)
# ---------------------------------------------------------------------------
def insufficient(n: int) -> str:
    return f"insufficient data (n={n})"


def per_component_recall(records: List[dict], min_support: int = MIN_EVAL_SUPPORT) -> Dict[str, object]:
    """Per first-listed analyst component: n, hit@1, hit@3 (or 'insufficient data').

    ``records`` are prediction records with ``truth_components`` (ordered)
    and ``pred_components`` (ranked).
    """
    acc: Dict[str, List[int]] = defaultdict(lambda: [0, 0, 0])
    for r in records:
        truth = r.get("truth_components") or []
        if not truth:
            continue
        c = truth[0]
        pred = r.get("pred_components") or []
        acc[c][0] += 1
        acc[c][1] += int(bool(pred[:1]) and pred[0] == c)
        acc[c][2] += int(c in pred[:3])
    out: Dict[str, object] = {}
    for c, (n, h1, h3) in sorted(acc.items(), key=lambda x: -x[1][0]):
        out[c] = insufficient(n) if n < min_support else {"n": n, "hit@1": round(h1 / n, 4), "hit@3": round(h3 / n, 4)}
    return out


def score_records(records: List[dict], engine: str = "custom") -> dict:
    """``score()``-compatible metrics from precomputed per-particle records.

    Each record: ``truth_family``, ``pred_family``, ``truth_components``,
    ``pred_components``. Used when predictions come from cross-validation
    (each particle predicted by a model that has not seen its complaint).
    """
    sites, spectra, preds = {}, {}, {}
    for i, r in enumerate(records):
        key = str(i)
        # score() passes site["location"] to fn; the record key rides along there
        sites[key] = {"family_code": r.get("truth_family") or "",
                      "components": "|".join(r.get("truth_components") or []), "location": key}
        spectra[key] = [1]
        preds[key] = (r.get("pred_family") or "ABSTAIN", list(r.get("pred_components") or []))

    res = score(lambda _sp, key: preds[key], sites, spectra, engine)
    res["per_component_recall"] = per_component_recall(records)
    return res
