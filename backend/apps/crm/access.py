"""Who sees which sales records. Sales employees (Employees of the Sales department) work on their own
opportunities and quotations; the Sales Manager sees the whole branch. Branch isolation comes first."""
from django.db.models import Q


def is_sales_manager(user):
    return user.is_super_admin or "sales_manager" in user.role_codes


def sees_whole_branch(user):
    """Sales Manager, Super Admin, and the roles that read sales records for their own work."""
    return user.is_super_admin or bool(user.role_codes & {"sales_manager", "finance", "project_manager"})


def own_opportunities(user):
    return Q(owner=user)


def own_quotes(user, prefix=""):
    return Q(**{f"{prefix}salesperson": user})
