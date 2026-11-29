"""Rule-set service: versioning, routing, defaults (services/rules/ruleset.py, design C.1/C.3)."""
import pytest

from services.rules import ruleset as R


def test_version_zero_when_nothing_saved():
    for ws in ("cri", "crin"):
        rules = R.get_active_ruleset(ws)
        assert rules.version == 0 and rules.is_default and rules.id is None
        assert rules.engine == R.SHIPPED_ENGINE[ws]
        assert rules.meta()["defaultsChecksum"] == R.defaults_checksum(ws)


def test_save_creates_versions_and_moves_active_flag():
    from apps.rules.models import CRIRuleSet

    m1 = R.save_ruleset("cri", {"families": {"F3": {"enabled": False}}}, user="t")
    m2 = R.save_ruleset("cri", {"engine": "combined", "component_prior_weight": 0.5}, user="t")
    assert (m1["version"], m2["version"]) == (1, 2)
    assert CRIRuleSet.objects.using("default").filter(is_active=True).count() == 1
    active = R.get_active_ruleset("cri")
    assert active.version == 2 and active.engine == "combined" and not active.is_default
    assert active.overrides == {"component_prior_weight": 0.5}


def test_invalid_payload_leaves_active_unchanged():
    R.save_ruleset("crin", {"location_prior_weight": 0.4})
    before = R.get_active_ruleset("crin")
    with pytest.raises(R.RuleSetValidationError) as exc:
        R.save_ruleset("crin", {"families": {"CRIN-F4": {"element_bands": {"Cr": {"min": 2.2, "max": 0.6}}}}})
    assert exc.value.errors[0]["code"] == "min_gt_max"
    assert R.get_active_ruleset("crin") == before


def test_reset_is_a_new_version_and_activate_restores():
    R.save_ruleset("crin", {"families": {"CRIN-F6": {"enabled": False}}})
    reset = R.reset_ruleset("crin")
    active = R.get_active_ruleset("crin")
    assert active.version == reset["version"] == 2 and active.overrides == {} and active.is_default
    R.activate("crin", 1)
    assert R.get_active_ruleset("crin").overrides == {"families": {"CRIN-F6": {"enabled": False}}}
    with pytest.raises(LookupError):
        R.activate("crin", 99)


def test_rows_are_stored_in_their_workspace_database():
    from apps.crin.models import CRINRuleSet
    from apps.rules.models import CRIRuleSet

    R.save_ruleset("crin", {"location_prior_weight": 0.2})
    R.save_ruleset("cri", {"component_prior_weight": 0.2})
    assert CRINRuleSet.objects.using("crin").count() == 1
    assert CRIRuleSet.objects.using("default").count() == 1
    from django.db import connections

    with connections["default"].cursor() as c:
        tables = connections["default"].introspection.table_names(c)
    assert "crin_rule_sets" not in tables and "cri_rule_sets" in tables
    with connections["crin"].cursor() as c:
        tables = connections["crin"].introspection.table_names(c)
    assert "cri_rule_sets" not in tables and "crin_rule_sets" in tables


def test_cache_follows_saves():
    R.save_ruleset("cri", {"families": {"F3": {"enabled": False}}})
    kb1 = R.build_cri_kb(R.get_active_ruleset("cri"))
    assert "F3" not in kb1.families
    R.save_ruleset("cri", {"families": {"F4": {"enabled": False}}})
    kb2 = R.build_cri_kb(R.get_active_ruleset("cri"))
    assert "F3" in kb2.families and "F4" not in kb2.families


def test_defaults_build_the_shipped_objects():
    from rule_engine.scoring import current_params, get_knowledge_base

    d = R.default_rules("cri")
    assert R.build_cri_kb(d) is get_knowledge_base()
    assert R.cri_scoring_params(d) == current_params()
    assert R.crin_particle_params(R.default_rules("crin")) is None
