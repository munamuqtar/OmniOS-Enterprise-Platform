"""
Which password policy applies when HR or a Super Admin sets someone's password.

Employee logins (the Employee role and no other) get a simple rule for demo convenience: at least
EMPLOYEE_MIN_LENGTH characters, digits allowed ("123"). This applies only when HR or a Super Admin
creates the login or resets its password, never when people change their own password.
Every other login keeps the strong policy of settings.AUTH_PASSWORD_VALIDATORS, which is not weakened.
README, Known limitations: production should enforce the strong policy for everyone.
"""
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

EMPLOYEE_MIN_LENGTH = 3


def is_plain_employee(role_codes):
    return set(role_codes) == {"employee"}


def validate_employee_password(password):
    if len(password or "") < EMPLOYEE_MIN_LENGTH:
        raise ValidationError(f"Use at least {EMPLOYEE_MIN_LENGTH} characters.", code="password_too_short")


def validate_password_set_by_admin(password, role_codes, user=None, own_account=False):
    """The policy for a password that HR or a Super Admin sets for the login with these roles."""
    if is_plain_employee(role_codes) and not own_account:
        validate_employee_password(password)
    else:
        validate_password(password, user=user)
