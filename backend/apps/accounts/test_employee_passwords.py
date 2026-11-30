"""Employee logins accept a simple password (3+ characters) when HR or a Super Admin sets it.
Every other login, and your own account, keeps the strong policy (settings.AUTH_PASSWORD_VALIDATORS)."""
import json
import logging
from io import StringIO
from django.conf import settings
from django.core.management import call_command
from django.test import TestCase
from apps.audit.models import AuditLog
from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.hr.models import Employee
from apps.organizations.models import Organization

STRONG = "Str0ng!Passw0rd"
TOO_SHORT = "Use at least 3 characters."


class CaptureLogs(logging.Handler):
    def __init__(self):
        super().__init__(level=logging.DEBUG)
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage() + " " + json.dumps(getattr(record, "args", None), default=str))


class EmployeePasswordTests(TestCase):
    def setUp(self):
        call_command("seed_roles", stdout=StringIO())
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.hr_user = make_user("hr_a", "hr", [self.a])
        self.admin_user = make_user("root", "super_admin", [])
        self.hr, self.admin = api_client(self.hr_user), api_client(self.admin_user)

    def new_employee(self, client, username, password):
        return client.post("/api/v1/employees/", {
            "full_name": f"{username.title()} Test", "email": f"{username}@acme.test", "branch": str(self.a.id),
            "hire_date": "2025-01-01", "work_department": "project", "username": username, "password": password,
        }, format="json")

    def new_user(self, username, roles, password, client=None):
        return (client or self.admin).post("/api/v1/users/", {
            "username": username, "email": f"{username}@acme.test", "first_name": username.title(), "password": password,
            "role_codes": roles, "branch_ids": [str(self.a.id)], "work_department": "sales"}, format="json")

    # ---- the simple rule, for Employee logins
    def test_hr_and_super_admin_create_an_employee_with_123(self):
        for client, username in ((self.hr, "ali"), (self.admin, "bashir")):
            with self.subTest(by=username):
                res = self.new_employee(client, username, "123")
                self.assertEqual(res.status_code, 201, res.data)
                user = User.objects.get(username=username)
                self.assertTrue(user.check_password("123"))
                self.assertEqual(user.role_codes, {"employee"})
                self.assertEqual(api_client(user).get("/api/v1/auth/me/").status_code, 200)

    def test_digits_only_and_a_name_like_password_are_fine_for_an_employee(self):
        self.assertEqual(self.new_employee(self.hr, "cali", "cali").status_code, 201)       # like the username
        self.assertEqual(self.new_employee(self.hr, "dahir", "000").status_code, 201)       # numeric, common

    def test_12_is_rejected_with_a_field_error(self):
        for pw in ("12", "1", " "):
            res = self.new_employee(self.hr, "short", pw)
            self.assertEqual(res.status_code, 400)
            self.assertIn("password", res.data["errors"])
        res = self.new_employee(self.hr, "short", "12")
        self.assertEqual(res.data["errors"]["password"], [TOO_SHORT])
        self.assertFalse(User.objects.filter(username="short").exists())                   # nothing half-created

    def test_hr_resets_an_employee_to_123(self):
        self.new_employee(self.hr, "ali", STRONG)
        emp = Employee.objects.get(user__username="ali")
        url = f"/api/v1/employees/{emp.id}/reset-password/"
        bad = self.hr.post(url, {"password": "12"}, format="json")
        self.assertEqual((bad.status_code, bad.data["errors"]["password"]), (400, [TOO_SHORT]))
        self.assertEqual(self.hr.post(url, {"password": "123"}, format="json").status_code, 200)
        emp.user.refresh_from_db()
        self.assertTrue(emp.user.check_password("123"))

    def test_super_admin_creates_and_resets_an_employee_login_on_the_users_page_with_123(self):
        res = self.new_user("emp1", ["employee"], "123")
        self.assertEqual(res.status_code, 201, res.data)
        user = User.objects.get(username="emp1")
        res = self.admin.put(f"/api/v1/users/{user.id}/", {"username": "emp1", "email": "emp1@acme.test", "password": "456"},
                             format="json")
        self.assertEqual(res.status_code, 200, res.data)
        user.refresh_from_db()
        self.assertTrue(user.check_password("456"))
        self.assertIn("password", self.new_user("emp2", ["employee"], "12").data["errors"])

    # ---- the strong policy, everywhere else
    def test_other_roles_created_with_123_are_still_rejected(self):
        for role in ("super_admin", "hr", "sales_manager", "finance", "project_manager"):
            with self.subTest(role=role):
                res = self.new_user(f"u_{role}", [role], "123")
                self.assertEqual(res.status_code, 400)
                self.assertIn("password", res.data["errors"])
                self.assertNotEqual(res.data["errors"]["password"], [TOO_SHORT])         # the strong messages
                self.assertFalse(User.objects.filter(username=f"u_{role}").exists())
                self.assertEqual(self.new_user(f"u_{role}", [role], STRONG).status_code, 201)

    def test_changing_another_role_or_your_own_password_to_123_is_rejected(self):
        fin = make_user("fin_a", "finance", [self.a])
        res = self.admin.put(f"/api/v1/users/{fin.id}/", {"username": "fin_a", "email": fin.email, "password": "123"}, format="json")
        self.assertIn("password", res.data["errors"])
        res = self.admin.put(f"/api/v1/users/{self.admin_user.id}/", {"username": "root", "email": self.admin_user.email,
                                                                       "password": "123"}, format="json")
        self.assertIn("password", res.data["errors"])
        # promoting an employee login to Finance in the same request: the new role decides
        self.new_user("emp3", ["employee"], "123")
        emp3 = User.objects.get(username="emp3")
        res = self.admin.put(f"/api/v1/users/{emp3.id}/", {"username": "emp3", "email": "emp3@acme.test", "password": "789",
                                                           "role_codes": ["finance"], "branch_ids": [str(self.a.id)]}, format="json")
        self.assertIn("password", res.data["errors"])

    def test_resetting_an_employee_record_linked_to_a_finance_login_keeps_the_strong_policy(self):
        fin = make_user("fin_b", "finance", [self.a])
        emp = Employee.objects.create(user=fin, employee_number="E-F", first_name="Fin", last_name="B", email="fb@acme.test",
                                      branch=self.a, hire_date="2025-01-01", work_department="finance")
        res = self.admin.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": "123"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("password", res.data["errors"])

    def test_the_global_validators_are_unchanged(self):
        self.assertEqual([v["NAME"].rsplit(".", 1)[1] for v in settings.AUTH_PASSWORD_VALIDATORS],
                         ["UserAttributeSimilarityValidator", "MinimumLengthValidator",
                          "CommonPasswordValidator", "NumericPasswordValidator"])

    # ---- the password is never returned, logged or audited
    def test_the_password_is_never_returned_logged_or_audited(self):
        secret = "q7x"
        handler = CaptureLogs()
        root = logging.getLogger()
        old_level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            res = self.new_employee(self.hr, "secretive", secret)
            emp = Employee.objects.get(user__username="secretive")
            reset = self.hr.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": "z9y"}, format="json")
            users = self.new_user("emp9", ["employee"], "w5v")
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)
        for r in (res, reset, users):
            for pw in (secret, "z9y", "w5v"):
                self.assertNotIn(pw.encode(), r.content)
        audit = json.dumps(list(AuditLog.objects.values()), default=str)
        logs = "\n".join(handler.lines)
        for pw in (secret, "z9y", "w5v"):
            self.assertNotIn(pw, audit)
            self.assertNotIn(pw, logs)
