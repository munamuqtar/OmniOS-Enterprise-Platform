"""Tells drf-spectacular that the audit-aware JWT authentication is a Bearer token, so Swagger shows it."""
from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme


class AuditJWTScheme(SimpleJWTScheme):
    target_class = "apps.audit.authentication.AuditJWTAuthentication"
    name = "jwtAuth"
