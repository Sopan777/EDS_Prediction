"""
apps/rules/models.py
====================
Versioned, immutable prediction rule sets (design.md C.1).

``AbstractPredictionRuleSet`` holds the columns; each workspace has its own
concrete table in its own database:

* ``CRIRuleSet``  - app ``rules``, table ``cri_rule_sets``, database ``default``
* ``CRINRuleSet`` - app ``crin``,  table ``crin_rule_sets``, database ``crin``
  (defined in apps/crin/models.py)

Rows are never edited: saving creates ``version = max + 1`` and moves the
single ``is_active`` flag inside one transaction. "Reset to defaults" is a new
version with empty overrides and ``is_reset = True``. Version 0 is the virtual
shipped-defaults rule set and has no row.

Named ``*RuleSet`` to stay clear of ``rule_engine.models.RuleSet`` (the
dataclass of the retired engine).
"""
import json

from django.db import models


class AbstractPredictionRuleSet(models.Model):
    version = models.PositiveIntegerField()
    name = models.CharField(max_length=128, blank=True, default="")
    engine = models.CharField(max_length=24)
    overrides_json = models.TextField(default="{}")
    checksum = models.CharField(max_length=64)
    defaults_checksum = models.CharField(max_length=64)
    is_active = models.BooleanField(default=False)
    is_reset = models.BooleanField(default=False)
    parent_version = models.PositiveIntegerField(null=True, blank=True)
    created_at = models.CharField(max_length=32)
    created_by = models.CharField(max_length=128, blank=True, default="")
    notes = models.TextField(blank=True, default="")

    class Meta:
        abstract = True
        ordering = ["-version"]

    def get_overrides(self) -> dict:
        try:
            return json.loads(self.overrides_json or "{}")
        except Exception:
            return {}


class CRIRuleSet(AbstractPredictionRuleSet):
    class Meta(AbstractPredictionRuleSet.Meta):
        app_label = "rules"
        db_table = "cri_rule_sets"
        constraints = [
            models.UniqueConstraint(fields=["version"], name="cri_rule_sets_unique_version"),
            models.UniqueConstraint(fields=["is_active"], condition=models.Q(is_active=True),
                                    name="cri_rule_sets_one_active"),
        ]
