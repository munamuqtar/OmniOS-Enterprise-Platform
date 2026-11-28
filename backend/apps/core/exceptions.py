from rest_framework.exceptions import PermissionDenied
from rest_framework.views import exception_handler


class FieldPermissionDenied(PermissionDenied):
    """403 that still says which field was refused, e.g. {"role_codes": ["HR can only create Employee logins."]}."""
    def __init__(self, fields, message="You are not allowed to do this."):
        super().__init__(message)
        self.fields = fields


def custom_exception_handler(exc, context):
    response = exception_handler(exc, context)
    if response is not None:
        detail = response.data
        message = "Validation failed" if response.status_code == 400 else str(
            detail.get("detail", "Request failed")) if isinstance(detail, dict) else "Request failed"
        errors = detail if response.status_code == 400 else getattr(exc, "fields", None)
        response.data = {"success": False, "message": message, "data": None, "errors": errors}
    return response
