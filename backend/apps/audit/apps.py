from django.apps import AppConfig

class AuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.audit"

    def ready(self):
        from . import schema, signals     # noqa: F401  (schema registers the OpenAPI auth extension)
        signals.connect()