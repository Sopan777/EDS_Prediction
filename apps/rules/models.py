"""
apps/rules/models.py
====================
Versioned, immutable prediction rule sets.

``AbstractPredictionRuleSet`` holds the columns; each workspace has its own
concrete table in its own database:

* ``CRIRuleSet``  - app ``rules``, table ``cri_rule_sets``, database ``default``
* ``CRINRuleSet`` - app ``crin``,  table ``crin_rule_sets``, database ``crin``
  (defined in apps/crin/models.py)

Rows are never edited: saving creates ``version = max + 1`` and moves the
single ``is_active`` flag inside one transaction. "Reset to defaults" is a new
version with empty overrides and ``is_reset = True``. Version 0 is the virtual
shipped-defaults rule set and has no row.

Every save, reset, activation and rollback also writes one append-only
``*RuleChangeEvent`` row (same database, same transaction) with the actor, the
action and the versions involved.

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


class AbstractRuleChangeEvent(models.Model):
    """Append-only record of one rule-set change. Rows cannot be updated or deleted."""

    ACTIONS = ("save", "reset", "activate", "rollback")

    occurred_at = models.CharField(max_length=32)
    workspace = models.CharField(max_length=8)
    action = models.CharField(max_length=16)
    version = models.PositiveIntegerField()
    previous_version = models.PositiveIntegerField(null=True, blank=True)
    checksum = models.CharField(max_length=64, blank=True, default="")
    actor_id = models.CharField(max_length=128)
    actor_name = models.CharField(max_length=128, blank=True, default="")
    actor_role = models.CharField(max_length=128, blank=True, default="")
    actor_verified = models.BooleanField(default=False)

    class Meta:
        abstract = True
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("rule change events are append-only")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("rule change events are append-only")

    def as_dict(self) -> dict:
        return {"occurredAt": self.occurred_at, "workspace": self.workspace, "action": self.action,
                "version": self.version, "previousVersion": self.previous_version, "checksum": self.checksum,
                "actorId": self.actor_id, "actorName": self.actor_name, "actorRole": self.actor_role,
                "actorVerified": self.actor_verified}


class CRIRuleChangeEvent(AbstractRuleChangeEvent):
    class Meta(AbstractRuleChangeEvent.Meta):
        app_label = "rules"
        db_table = "cri_rule_change_events"
