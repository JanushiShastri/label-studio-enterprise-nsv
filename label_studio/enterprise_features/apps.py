"""App configuration for the enterprise_features sidecar."""
from django.apps import AppConfig


class EnterpriseFeaturesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "enterprise_features"
    verbose_name = "Enterprise-style workflow features"

    def ready(self):
        from .signals import _connect_signals
        _connect_signals()
