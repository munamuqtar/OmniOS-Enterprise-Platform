"""The old "Sales" role is split: branch managers become Sales Manager, the other salespeople become
Employees of the Sales department. Their opportunities, customers and quotations stay assigned to them
(those rows point at the user, which does not change). Existing employee profiles also get a department."""
import uuid
from django.db import migrations

# Department of an existing profile, from the user's role ...
BY_ROLE = {"project_manager": "project", "finance": "finance", "hr": "hr"}
# ... or, for plain employees, from the code or name of their organizational unit.
BY_UNIT = (("SAL", "sales"), ("FIN", "finance"), ("HR", "hr"), ("ENG", "project"), ("PRJ", "project"),
           ("SALES", "sales"), ("FINANCE", "finance"), ("HUMAN", "hr"), ("ENGINEER", "project"), ("PROJECT", "project"))


def _unit_department(emp):
    unit = emp.department
    if unit is None:
        return None
    for key, dept in BY_UNIT:
        if unit.code.upper().startswith(key) or unit.name.upper().startswith(key):
            return dept
    return None


def forwards(apps, schema_editor):
    Role = apps.get_model("access_control", "Role")
    UserRole = apps.get_model("accounts", "UserRole")
    UserBranch = apps.get_model("accounts", "UserBranch")
    Branch = apps.get_model("branches", "Branch")
    Employee = apps.get_model("hr", "Employee")

    manager_role, _ = Role.objects.get_or_create(code="sales_manager", defaults={"name": "Sales Manager"})
    employee_role, _ = Role.objects.get_or_create(code="employee", defaults={"name": "Employee"})

    # departments of the profiles that already exist
    for emp in Employee.objects.select_related("department").filter(user__isnull=False):
        codes = set(UserRole.objects.filter(user_id=emp.user_id).values_list("role__code", flat=True))
        dept = next((BY_ROLE[c] for c in BY_ROLE if c in codes), None)
        if dept is None and "sales" in codes:
            dept = "sales"
        if dept is None and "employee" in codes:
            dept = _unit_department(emp)
        if dept:
            emp.work_department = dept
            emp.save(update_fields=["work_department"])
    for emp in Employee.objects.select_related("department").filter(user__isnull=True):
        dept = _unit_department(emp)
        if dept:
            emp.work_department = dept
            emp.save(update_fields=["work_department"])

    old = Role.objects.filter(code="sales").first()
    if old is None:
        return
    for link in UserRole.objects.filter(role=old).select_related("user"):
        user = link.user
        if Branch.objects.filter(manager_id=user.id).exists():
            UserRole.objects.get_or_create(user=user, role=manager_role)
        else:
            UserRole.objects.get_or_create(user=user, role=employee_role)
            emp = Employee.objects.filter(user_id=user.id).first()
            if emp is None:
                branch_id = UserBranch.objects.filter(user_id=user.id).values_list("branch_id", flat=True).first()
                if branch_id is not None and not Employee.objects.filter(email__iexact=user.email).exists():
                    emp = Employee.objects.create(
                        user_id=user.id, employee_number="EMP-" + uuid.uuid4().hex[:6].upper(),
                        first_name=user.first_name or user.username, last_name=user.last_name, email=user.email,
                        branch_id=branch_id, hire_date=user.created_at.date(), work_department="sales")
            if emp is not None and emp.work_department != "sales":
                emp.work_department = "sales"
                emp.save(update_fields=["work_department"])
        link.delete()
    old.delete()


def backwards(apps, schema_editor):
    Role = apps.get_model("access_control", "Role")
    UserRole = apps.get_model("accounts", "UserRole")
    Employee = apps.get_model("hr", "Employee")
    sales, _ = Role.objects.get_or_create(code="sales", defaults={"name": "Sales"})
    for link in UserRole.objects.filter(role__code="sales_manager"):
        UserRole.objects.get_or_create(user_id=link.user_id, role=sales)
        link.delete()
    for emp in Employee.objects.filter(work_department="sales", user__isnull=False):
        if UserRole.objects.filter(user_id=emp.user_id, role__code="employee").exists():
            UserRole.objects.filter(user_id=emp.user_id, role__code="employee").delete()
            UserRole.objects.get_or_create(user_id=emp.user_id, role=sales)
    Role.objects.filter(code="sales_manager", userrole__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("hr", "0003_employee_work_department"),
        ("access_control", "0002_sales_manager_role"),
        ("accounts", "0002_initial"),
        ("branches", "0001_initial"),
    ]
    operations = [migrations.RunPython(forwards, backwards)]
