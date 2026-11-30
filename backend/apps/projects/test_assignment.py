import datetime
from django.utils import timezone
from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.organizations.models import Organization
from .models import Project, ProjectMember, Task

TODAY = datetime.date.today()
iso = lambda n: (TODAY + datetime.timedelta(days=n)).isoformat()


class TaskAssignmentTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.pm_u = make_user("pm", "project_manager", [self.a])
        self.pm = api_client(self.pm_u)
        self.dev_u, self.dev2_u = make_user("dev", "project_employee", [self.a]), make_user("dev2", "project_employee", [self.a])
        self.seller_u = make_user("seller", "sales", [self.a])
        self.far_u = make_user("far", "project_employee", [self.b])
        cli = Client.objects.create(name="C", email="c@x.com", branch=self.a)
        self.project = Project.objects.create(project_code="P1", name="ERP", client=cli, branch=self.a, manager=self.pm_u,
                                              start_date=TODAY, end_date=TODAY + datetime.timedelta(days=60), status="active")
        for u in (self.dev_u, self.dev2_u):
            ProjectMember.objects.create(project=self.project, employee=u.employee_profile)

    def task(self, client=None, **over):
        body = {"project": str(self.project.id), "title": "Build API", "assigned_employee": str(self.dev_u.employee_profile.id),
                "start_date": iso(0), "due_date": iso(5), "estimated_hours": "12.5", **over}
        return (client or self.pm).post("/api/v1/tasks/", body, format="json")

    def test_pm_assigns_with_dates_and_estimated_hours(self):
        res = self.task()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual((res.data["start_date"], res.data["due_date"], res.data["estimated_hours"], res.data["assignee_name"]),
                         (iso(0), iso(5), "12.50", "dev Test"))

    def test_dates_and_hours_are_validated(self):
        res = self.task(start_date=None, estimated_hours=None)
        self.assertEqual(set(res.data["errors"]), {"start_date", "estimated_hours"})
        self.assertIn("deadline", self.task(due_date=iso(-1)).data["errors"])          # before the planned start
        for bad in ("0", "-3"):
            with self.subTest(hours=bad):
                self.assertIn("estimated_hours", self.task(estimated_hours=bad).data["errors"])
        self.assertIn("deadline", self.task(due_date=None).data["errors"])
        both = self.task(due_date=iso(-1), estimated_hours="0").data["errors"]
        self.assertEqual(set(both), {"deadline", "estimated_hours"})                      # reported together

    def test_only_project_department_employees_of_the_branch(self):
        res = self.pm.post(f"/api/v1/projects/{self.project.id}/members/", {"employee": str(self.seller_u.employee_profile.id)},
                           format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Project department", str(res.data["errors"]["employee"]))
        res = self.pm.post(f"/api/v1/projects/{self.project.id}/members/", {"employee": str(self.far_u.employee_profile.id)},
                           format="json")
        self.assertIn("different branch", str(res.data["errors"]["employee"]))
        res = self.task(assigned_employee=str(self.seller_u.employee_profile.id))
        self.assertIn("assigned_employee", res.data["errors"])

    def test_project_employee_sees_only_own_tasks_with_overdue_flag(self):
        self.task(title="Mine")
        self.task(title="Theirs", assigned_employee=str(self.dev2_u.employee_profile.id))
        mine = Task.objects.get(title="Mine")
        mine.start_date, mine.deadline = TODAY - datetime.timedelta(days=9), timezone.now() - datetime.timedelta(days=2)
        mine.save()
        mine = api_client(self.dev_u).get("/api/v1/tasks/").data["results"]
        self.assertEqual([(t["title"], t["is_overdue"], t["start_date"] is not None) for t in mine], [("Mine", True, True)])
        self.assertEqual(len(self.pm.get("/api/v1/tasks/").data["results"]), 2)                  # PM: the whole branch
        other_pm = api_client(make_user("pm_b", "project_manager", [self.b]))
        self.assertEqual(other_pm.get("/api/v1/tasks/").data["count"], 0)

    def test_task_assignment_is_403_for_everyone_but_the_pm(self):
        for role in ("sales", "project_employee", "finance_employee", "sales_manager", "finance", "hr"):
            with self.subTest(role=role):
                c = api_client(make_user(f"u_{role}", role, [self.a]))
                self.assertEqual(self.task(client=c).status_code, 403)
        self.assertEqual(Task.objects.count(), 0)

    def test_sales_employee_gets_403_on_project_management(self):
        c = api_client(self.seller_u)
        self.assertEqual(c.post(f"/api/v1/projects/{self.project.id}/members/", {}, format="json").status_code, 403)
        self.assertEqual(c.post(f"/api/v1/projects/{self.project.id}/status/", {"status": "on_hold"}, format="json").status_code, 403)
        self.assertEqual(c.get("/api/v1/projects/handovers/").status_code, 403)
        self.assertEqual(c.get("/api/v1/dashboard/projects/").status_code, 403)
