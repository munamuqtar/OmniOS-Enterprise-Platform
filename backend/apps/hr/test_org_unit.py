"""The org. unit (Employee.department) is no longer on the employee forms. It stays optional in the API."""
from apps.hr.models import Department, Employee
from .test_phase_b import HRBase, wrapped


class OrgUnitOptionalTests(HRBase):
    def test_create_without_an_org_unit(self):
        data = wrapped(self.new_employee(), 201)             # the body has no "department" key at all
        self.assertIsNone(data["department"])
        self.assertIsNone(Employee.objects.get(pk=data["id"]).department)
        self.assertEqual(data["work_department"], "project")

    def test_editing_without_the_field_keeps_an_existing_org_unit(self):
        unit = Department.objects.create(organization=self.org, name="Engineering", code="ENG")
        emp, _ = self.employee(department=str(unit.id))     # still accepted, for API compatibility
        self.assertEqual(emp.department, unit)
        body = {"full_name": "Ali Hassan", "email": emp.email, "branch": str(self.a.id), "hire_date": "2025-01-01",
                "work_start": "08:00", "work_end": "16:00", "hours_per_day": "8", "working_days": [0, 1, 2, 3, 4],
                "work_department": "sales", "position": "Lead", "status": "active"}
        res = self.hr.put(f"/api/v1/employees/{emp.id}/", body, format="json")
        self.assertEqual(res.status_code, 200, res.data)
        emp.refresh_from_db()
        self.assertEqual((emp.department, emp.work_department, emp.position), (unit, "sales", "Lead"))

    def test_the_department_choices_are_unchanged(self):
        self.assertEqual([c for c, _ in Employee.WorkDepartment.choices], ["sales", "finance", "project", "hr", "other"])
        res = self.new_employee(username="z", email="z@acme.test", work_department="engineering")
        self.assertIn("work_department", res.data["errors"])
