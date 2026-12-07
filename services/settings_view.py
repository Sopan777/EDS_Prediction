"""
services/settings_view.py
=========================
Context for the System & Engine part of the Settings page, shared by CRI and CRIN
(templates/partials/settings_header.html and settings_system.html).

Values come from the active rule set, so this page and the "Prediction rules" page always agree.
"""
from __future__ import annotations

from typing import Any, Dict, List


def _pct(v: Any) -> str:
    try:
        return f"{float(v) * 100:.1f}%"
    except (TypeError, ValueError):
        return "-"


def _num(v: Any) -> str:
    try:
        return f"{float(v):g}"
    except (TypeError, ValueError):
        return "-"


def _rules(workspace: str):
    from services.rules import ruleset
    try:
        rules = ruleset.get_active_ruleset(workspace)
    except Exception:  # fresh install without the rule-set table
        rules = ruleset.default_rules(workspace)
    return ruleset, rules


def rule_summary(workspace: str) -> Dict[str, Any]:
    ruleset, rules = _rules(workspace)
    label = ruleset.ENGINE_LABELS[workspace].get(rules.engine, rules.engine)
    return {
        "version": rules.version or 0,
        "name": rules.name or ("Shipped defaults" if rules.is_default else f"Version {rules.version}"),
        "engine": rules.engine,
        "engineLabel": label,
        "checksum": rules.checksum[:12],
        "isDefault": rules.is_default,
    }


def standards_rows(workspace: str) -> List[Dict[str, str]]:
    """Calibration and threshold rows read from the effective (shipped + overrides) settings."""
    ruleset, rules = _rules(workspace)
    eff = ruleset.effective_settings(workspace, rules)
    abst = (eff.get("abstention") or {}).get(workspace, {})
    rows: List[Dict[str, str]] = []
    if workspace == "cri":
        rows += [
            {"label": "Excluded non-alloy elements", "value": "C, O, N, F, Ca, K, Na, Cl, Mg"},
            {"label": "Standardized distance metric", "value": "z = |x - median| / IQR"},
            {"label": "Historic component prior weight", "value": _num(eff.get("component_prior_weight"))},
            {"label": "Family: min compatibility", "value": _num(abst.get("min_compatibility"))},
            {"label": "Family: min margin", "value": _num(abst.get("min_margin"))},
            {"label": "Component: min compatibility", "value": _num(abst.get("component_min_compatibility"))},
        ]
    else:
        rows += [
            {"label": "Location prior weight", "value": _num(eff.get("location_prior_weight"))},
            {"label": "Identified: min probability", "value": _num(abst.get("identified_min_p"))},
            {"label": "Identified: min margin", "value": _num(abst.get("identified_min_margin"))},
            {"label": "Ambiguous: min probability", "value": _num(abst.get("ambiguous_min_p"))},
            {"label": "Out-of-distribution distance (wt%)", "value": _num(abst.get("ood_l1_pct"))},
            {"label": "Baseline detector drift", "value": "Negative values clamped to 0.0"},
        ]
    rows.append({"label": "Multi-spectrum particle pooling", "value": "Arithmetic mean centroid"})
    return rows


TIERS = {
    "cri": [
        ("Tier 1: Material Family Classification",
         "Evaluates elemental concentration bands and stoichiometric ratio gates (e.g. Cr/Ni, Cu/Sn, W/Mo) without stochastic black-box distortion."),
        ("Tier 2: Component Statistical Matching",
         "Scores candidate components using standardized robust distance based on empirical medians and interquartile ranges (IQR)."),
    ],
    "crin": [
        ("Tier 1: Material Family Classification",
         "Classifies the particle into a material family from its elemental bands, with a location prior and an out-of-distribution check."),
        ("Tier 2: Injector Component and NaP Station",
         "Ranks the direct injector components of the family and, for indirect sources, the NaP assembly stations."),
    ],
}


def settings_context(workspace, cards, tabs):
    """Shared Settings page context (CRI and CRIN): header, cards, active rule set and thresholds."""
    from django.urls import reverse
    return {
        'st_eyebrow': 'System Configuration' if workspace == 'cri' else 'Workspace Isolation \u2022 Engine Configuration',
        'st_title': 'System Settings & Reference Data' if workspace == 'cri' else 'CRIN Module Settings & Preferences',
        'st_intro': ('Appearance, the active rule set, standard alloy presets and laboratory personnel.'
                     if workspace == 'cri' else
                     'Appearance, the active rule set and the database status of the CRIN workspace.'),
        # Prediction rules are edited in the Knowledge Base (Prediction Rules tab)
        'st_rules_url': reverse('knowledge_page' if workspace == 'cri' else 'crin:knowledge') + '?tab=rules',
        'st_tabs': tabs,
        'st_cards': cards,
        'st_rule': rule_summary(workspace),
        'st_tiers': TIERS[workspace],
        'st_standards': standards_rows(workspace),
    }
