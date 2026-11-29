from django.apps import AppConfig


class RulesConfig(AppConfig):
    """Versioned prediction rule sets (CRI rows here; CRIN rows in apps.crin)."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.rules"
    label = "rules"
    verbose_name = "Prediction rule settings"
