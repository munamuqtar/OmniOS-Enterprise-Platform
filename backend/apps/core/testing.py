import uuid
from rest_framework.test import APIClient
from apps.accounts.models import User, UserRole, UserBranch
from apps.access_control.models import Role

# Test shorthands: "sales" is a salesperson (an Employee of the Sales department), "project_employee" and
# "finance_employee" are Employees of those departments. The other codes are real roles.
DEPARTMENT_SHORTHANDS = {"sales": "sales", "project_employee": "project", "finance_employee": "finance"}


def make_user(username, role_code, branches=()):
    dept = DEPARTMENT_SHORTHANDS.get(role_code)
    code = "employee" if dept else role_code
    role, _ = Role.objects.get_or_create(code=code, defaults={"name": code})
    user = User.objects.create_user(username=username, email=f"{username}@test.com", password="Passw0rd!x1")
    UserRole.objects.create(user=user, role=role)
    for b in branches:
        UserBranch.objects.create(user=user, branch=b)
    if dept:
        from apps.hr.models import Employee
        Employee.objects.create(user=user, employee_number="T-" + uuid.uuid4().hex[:8].upper(), first_name=username,
                                last_name="Test", email=user.email, branch=branches[0], hire_date="2025-01-01",
                                work_department=dept)
    return user


def api_client(user):
    client = APIClient()
    client.force_authenticate(user)
    return client
