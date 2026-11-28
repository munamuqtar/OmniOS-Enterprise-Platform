from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.organizations.models import Organization
from .models import Employee

PW = "Str0ng!Passw0rd"


class HRViewTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.hr = api_client(make_user("hr_a", "hr", [self.a]))
        self.hr_b = api_client(make_user("hr_b", "hr", [self.b]))

    def create(self, client, username, dept, branch=None, status_code=201):
        res = client.post("/api/v1/employees/", {"full_name": f"{username.title()} Test", "email": f"{username}@x.test",
                          "branch": str((branch or self.a).id), "hire_date": "2025-01-01", "work_department": dept,
                          "username": username, "password": PW}, format="json")
        self.assertEqual(res.status_code, status_code, res.data)
        return res

    def test_hr_creates_with_a_department_and_sees_them_all(self):
        for name, dept in (("ali", "sales"), ("bea", "project"), ("cai", "finance")):
            self.create(self.hr, name, dept)
        Employee.objects.filter(email="cai@x.test").update(status="terminated")
        self.create(self.hr_b, "far", "sales", branch=self.b)
        rows = self.hr.get("/api/v1/employees/").data["results"]
        self.assertEqual({r["email"] for r in rows}, {"ali@x.test", "bea@x.test", "cai@x.test"})
        self.assertEqual(Employee.objects.get(email="bea@x.test").user.role_codes, {"employee"})
        by = lambda **f: {r["email"] for r in self.hr.get("/api/v1/employees/", f).data["results"]}
        self.assertEqual(by(work_department="sales"), {"ali@x.test"})
        self.assertEqual(by(status="terminated"), {"cai@x.test"})
        self.assertEqual(by(branch=str(self.a.id), work_department="project"), {"bea@x.test"})
        self.assertEqual(rows[0]["work_department_label"] in ("Sales", "Project", "Finance"), True)

    def test_department_is_required_and_validated(self):
        res = self.create(self.hr, "nodept", "", status_code=400)
        self.assertIn("work_department", res.data["errors"])
        res = self.create(self.hr, "bad", "marketing", status_code=400)
        self.assertIn("work_department", res.data["errors"])

    def test_other_branches_stay_invisible(self):
        far = self.create(self.hr_b, "far", "sales", branch=self.b).data["id"]
        self.assertEqual(self.hr.get(f"/api/v1/employees/{far}/").status_code, 404)
        self.assertEqual(self.hr.get("/api/v1/employees/", {"branch": str(self.b.id)}).data["count"], 0)
        self.assertEqual(self.hr.put(f"/api/v1/employees/{far}/", {"full_name": "X Y", "email": "far@x.test",
                         "branch": str(self.b.id), "hire_date": "2025-01-01"}, format="json").status_code, 404)
        self.create(self.hr, "intruder", "sales", branch=self.b, status_code=400)       # cannot create there either
