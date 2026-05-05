"""App configuration for the enterprise_features sidecar."""
from django.apps import AppConfig


class EnterpriseFeaturesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "enterprise_features"
    verbose_name = "Enterprise-style workflow features"

    def ready(self):
        # Import signal handlers so they register on app load.
        from . import signals  # noqa: F401
