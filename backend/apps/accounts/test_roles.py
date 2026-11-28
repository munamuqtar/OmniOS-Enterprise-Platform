from io import StringIO
from django.core.management import call_command
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.hr.models import Employee
from apps.organizations.models import Organization
from .models import User

PW = "Str0ng!Passw0rd"


class UserCreationRulesTests(TestCase):
    def setUp(self):
        call_command("seed_roles", stdout=StringIO())
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.admin = api_client(make_user("root", "super_admin", []))
        self.hr = api_client(make_user("hr_a", "hr", [self.a]))

    def create(self, client, username, roles, branch=None, **extra):
        return client.post("/api/v1/users/", {"username": username, "email": f"{username}@x.test", "password": PW,
                           "first_name": username.title(), "role_codes": roles,
                           "branch_ids": [str((branch or self.a).id)], **extra}, format="json")

    def test_super_admin_creates_every_staff_role(self):
        for role in ("super_admin", "hr", "sales_manager", "finance", "project_manager"):
            with self.subTest(role=role):
                res = self.create(self.admin, f"u_{role}", [role])
                self.assertEqual(res.status_code, 201, res.data)
                self.assertEqual(User.objects.get(username=f"u_{role}").role_codes, {role})

    def test_old_sales_role_no_longer_exists(self):
        res = self.create(self.admin, "old", ["sales"])
        self.assertEqual(res.status_code, 400)
        self.assertIn("role_codes", res.data["errors"])

    def test_hr_cannot_create_other_roles_403_with_a_field_error(self):
        for role in ("super_admin", "hr", "sales_manager", "finance", "project_manager"):
            with self.subTest(role=role):
                res = self.create(self.hr, f"x_{role}", [role])
                self.assertEqual(res.status_code, 403)
                self.assertIn("role_codes", res.data["errors"])
        self.assertFalse(User.objects.filter(username__startswith="x_").exists())

    def test_employee_needs_a_department_and_gets_its_profile_in_the_same_transaction(self):
        res = self.create(self.hr, "noDept", ["employee"])
        self.assertEqual(res.status_code, 400)
        self.assertIn("work_department", res.data["errors"])
        self.assertFalse(User.objects.filter(username="noDept").exists())
        res = self.create(self.hr, "sagal", ["employee"], work_department="sales")
        self.assertEqual(res.status_code, 201, res.data)
        emp = Employee.objects.get(user__username="sagal")
        self.assertEqual((emp.work_department, emp.branch_id, emp.user.role_codes), ("sales", self.a.id, {"employee"}))
        self.assertEqual(res.data["data"]["department"] if "data" in res.data else res.data["department"], "sales")
        self.assertEqual(self.create(self.admin, "dev", ["employee"], work_department="project").status_code, 201)

    def test_bad_department_and_role_mixes_are_field_errors(self):
        self.assertIn("work_department", self.create(self.admin, "e1", ["employee"], work_department="marketing").data["errors"])
        self.assertIn("role_codes", self.create(self.admin, "e2", ["employee", "finance"], work_department="sales").data["errors"])

    def test_hr_only_adds_employees_to_its_own_branches(self):
        res = self.create(self.hr, "far", ["employee"], branch=self.b, work_department="sales")
        self.assertEqual(res.status_code, 400)
        self.assertIn("branch_ids", res.data["errors"])

    def test_hr_cannot_list_or_edit_users(self):
        self.assertEqual(self.hr.get("/api/v1/users/").status_code, 403)
        target = make_user("t", "sales", [self.a])
        self.assertEqual(self.hr.put(f"/api/v1/users/{target.id}/", {"username": "t", "email": "t@test.com",
                                     "role_codes": ["finance"]}, format="json").status_code, 403)
        for role in ("sales_manager", "finance", "project_manager", "employee", "sales"):
            with self.subTest(role=role):
                self.assertEqual(self.create(api_client(make_user(f"c_{role}", role, [self.a])), f"n_{role}", ["employee"],
                                             work_department="sales").status_code, 403)

    def test_me_exposes_work_areas(self):
        seller = api_client(make_user("seller", "sales", [self.a]))
        me = seller.get("/api/v1/auth/me/").data["data"]
        self.assertEqual((me["roles"], me["work_department"]), (["employee"], "sales"))
        self.assertIn("sales", me["access"])


def targets(executor, hr_migration):
    """Every app at its latest migration, except HR at the given one."""
    leaves = [n for n in executor.loader.graph.leaf_nodes() if n[0] != "hr"]
    return leaves + [("hr", hr_migration)]


class SalesRoleMigrationTests(TransactionTestCase):
    """Branch managers with the old Sales role become Sales Managers; the other salespeople become Employees of
    the Sales department and keep what is assigned to them."""

    def test_sales_role_mapping(self):
        executor = MigrationExecutor(connection)
        OLD = targets(executor, "0003_employee_work_department")
        executor.migrate(OLD)
        old = executor.loader.project_state(OLD).apps
        Role, UserRole, UserBranch = (old.get_model("access_control", "Role"), old.get_model("accounts", "UserRole"),
                                      old.get_model("accounts", "UserBranch"))
        User_, Branch_, Org = old.get_model("accounts", "User"), old.get_model("branches", "Branch"), old.get_model("organizations", "Organization")
        Employee_, Opp, Client = old.get_model("hr", "Employee"), old.get_model("crm", "Opportunity"), old.get_model("crm", "Client")
        sales, _ = Role.objects.get_or_create(code="sales", defaults={"name": "Sales"})   # the reverse step recreates it
        pm_role, _ = Role.objects.get_or_create(code="project_manager", defaults={"name": "PM"})
        branch = Branch_.objects.create(organization=Org.objects.create(name="Acme", company_code="ACME"), name="A", branch_code="A")

        def user(name, role):
            u = User_.objects.create(username=name, email=f"{name}@x.com", password="x")
            UserRole.objects.create(user=u, role=role)
            UserBranch.objects.create(user=u, branch=branch)
            return u
        boss, seller, linked, pm = user("boss", sales), user("seller", sales), user("linked", sales), user("pm", pm_role)
        branch.manager = boss
        branch.save()
        Employee_.objects.create(user=linked, employee_number="E1", first_name="L", last_name="K", email="linked@x.com",
                                 branch=branch, hire_date="2025-01-01")
        Employee_.objects.create(user=pm, employee_number="E2", first_name="P", last_name="M", email="pm@x.com",
                                 branch=branch, hire_date="2025-01-01")
        client = Client.objects.create(name="C", email="c@x.com", branch=branch)
        opp = Opp.objects.create(name="Deal", branch=branch, owner=seller, expected_revenue=1, client=client)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        NEW = targets(executor, "0004_sales_role_to_sales_manager")
        executor.migrate(NEW)
        new = executor.loader.project_state(NEW).apps
        UR, Emp = new.get_model("accounts", "UserRole"), new.get_model("hr", "Employee")
        codes = lambda u: set(UR.objects.filter(user_id=u.id).values_list("role__code", flat=True))
        self.assertEqual(codes(boss), {"sales_manager"})
        self.assertEqual(codes(seller), {"employee"})
        self.assertEqual(Emp.objects.get(user_id=seller.id).work_department, "sales")        # profile created
        self.assertEqual(Emp.objects.get(user_id=linked.id).work_department, "sales")        # existing profile kept
        self.assertEqual(Emp.objects.get(user_id=pm.id).work_department, "project")
        self.assertFalse(new.get_model("access_control", "Role").objects.filter(code="sales").exists())
        self.assertEqual(new.get_model("crm", "Opportunity").objects.get(pk=opp.pk).owner_id, seller.id)

        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(executor.loader.graph.leaf_nodes())
