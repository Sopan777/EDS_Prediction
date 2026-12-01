import json
from django.db import models

class CRINAnalysisHistory(models.Model):
    """
    Historical storage for CRIN analysis results in the isolated crin_lab.db.
    """
    id = models.CharField(max_length=64, primary_key=True)
    timestamp = models.CharField(max_length=32)
    source_type = models.CharField(max_length=32, default='file')
    filename = models.CharField(max_length=255, null=True, blank=True)
    case_reference = models.CharField(max_length=128, null=True, blank=True)
    injector_model = models.CharField(max_length=128, null=True, blank=True)
    particle_location = models.CharField(max_length=128, null=True, blank=True)
    length_um = models.FloatField(null=True, blank=True)
    width_um = models.FloatField(null=True, blank=True)
    thickness_um = models.FloatField(null=True, blank=True)
    
    # Prediction decisions
    decision = models.CharField(max_length=32)  # IDENTIFIED, AMBIGUOUS, INSUFFICIENT_DATA, NON_METALLIC
    primary_component = models.CharField(max_length=128, null=True, blank=True)
    material_body = models.CharField(max_length=128, null=True, blank=True)
    material_grade = models.CharField(max_length=128, null=True, blank=True)
    compatibility = models.FloatField(null=True, blank=True)
    
    # Indirect NaP / Line Source
    probable_nap_source = models.TextField(null=True, blank=True)
    
    composition_json = models.TextField(default='{}')
    candidate_components_json = models.TextField(null=True, blank=True)
    full_result_json = models.TextField(null=True, blank=True)
    processing_time_s = models.FloatField(null=True, blank=True)

    class Meta:
        app_label = 'crin'
        db_table = 'crin_analysis_history'
        ordering = ['-timestamp']

    def get_composition(self):
        try:
            return json.loads(self.composition_json)
        except Exception:
            return {}

    def get_candidates(self):
        try:
            return json.loads(self.candidate_components_json) if self.candidate_components_json else []
        except Exception:
            return []

    def get_full_result(self):
        try:
            return json.loads(self.full_result_json) if self.full_result_json else None
        except Exception:
            return None

    @property
    def compatibility_pct(self):
        val = self.compatibility or 0.0
        if val <= 1.0:
            return round(val * 100)
        return round(val)

    @property
    def spectra_count(self):
        full = self.get_full_result()
        if isinstance(full, dict):
            if full.get('spectraCount'):
                return int(full['spectraCount'])
            per_spec = full.get('perSpectrum')
            if isinstance(per_spec, list) and per_spec:
                return len(per_spec)
        return 1


class CRINAuditLog(models.Model):
    """
    CRIN-specific audit log persisted in crin_lab.db.
    """
    id = models.CharField(max_length=64, primary_key=True)
    timestamp = models.CharField(max_length=32)
    user_id = models.CharField(max_length=64)
    user_name = models.CharField(max_length=128)
    user_role = models.CharField(max_length=64)
    action = models.TextField()
    action_type = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=128, null=True, blank=True)
    details_json = models.TextField(null=True, blank=True)
    impact_type = models.CharField(max_length=32, default='neutral')

    class Meta:
        app_label = 'crin'
        db_table = 'crin_audit_logs'
        ordering = ['-timestamp']

    def get_details(self):
        try:
            return json.loads(self.details_json) if self.details_json else {}
        except Exception:
            return {}


from apps.rules.models import AbstractPredictionRuleSet, AbstractRuleChangeEvent  # noqa: E402


class CRINRuleSet(AbstractPredictionRuleSet):
    """Versioned CRIN prediction rule set, stored in crin_lab.db (see apps/rules/models.py)."""

    class Meta(AbstractPredictionRuleSet.Meta):
        app_label = "crin"
        db_table = "crin_rule_sets"
        constraints = [
            models.UniqueConstraint(fields=["version"], name="crin_rule_sets_unique_version"),
            models.UniqueConstraint(fields=["is_active"], condition=models.Q(is_active=True),
                                    name="crin_rule_sets_one_active"),
        ]


class CRINRuleChangeEvent(AbstractRuleChangeEvent):
    """Append-only CRIN rule-set change record, stored in crin_lab.db."""

    class Meta(AbstractRuleChangeEvent.Meta):
        app_label = "crin"
        db_table = "crin_rule_change_events"
