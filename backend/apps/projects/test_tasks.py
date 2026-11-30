"""Tasks: deadline with a time inside the planned project, Project-department assignees, notification, My tasks
fields, overdue, and the time budget."""
import datetime
from decimal import Decimal
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.hr.models import Employee
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.timesheets.models import Timesheet
from . import services
from .models import ProjectMember, Task

TODAY = timezone.localdate()


def at(days, hour=10, minute=0):
    return timezone.make_aware(datetime.datetime.combine(TODAY + datetime.timedelta(days=days), datetime.time(hour, minute)))


def body(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    d = res.data
    return d["data"] if isinstance(d, dict) and "success" in d else d


class TaskRulesTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.pm_user = make_user("pm", "project_manager", [self.a])
        self.pm = api_client(self.pm_user)
        self.dev_user = make_user("dev", "project_employee", [self.a])
        self.dev = Employee.objects.get(user=self.dev_user)
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        p = services.create_handover_project("Portal", client, self.a, 1000, "", self.pm_user)
        self.project = services.plan_project(p, self.pm_user, TODAY, TODAY + datetime.timedelta(days=30))

    def create(self, **over):
        data = {"project": str(self.project.id), "title": "Build API", "start_date": TODAY.isoformat(),
                "deadline": at(10, 14, 30).isoformat(), "estimated_hours": "12", "assigned_employee": str(self.dev.id), **over}
        data = {k: v for k, v in data.items() if v is not None}
        return self.pm.post("/api/v1/tasks/", data, format="json")

    def test_deadline_has_a_time_and_the_date_follows(self):
        t = body(self.create(), 201)
        task = Task.objects.get(pk=t["id"])
        self.assertEqual((task.deadline, task.due_date, timezone.localtime(task.deadline).strftime("%H:%M")),
                         (at(10, 14, 30), (TODAY + datetime.timedelta(days=10)), "14:30"))
        self.assertEqual(t["due_date"], (TODAY + datetime.timedelta(days=10)).isoformat())
        self.assertIn("deadline", self.create(deadline=None).data["errors"])

    def test_deadline_inside_the_project_unless_the_pm_confirms(self):
        res = self.create(start_date=(TODAY - datetime.timedelta(days=3)).isoformat(), deadline=at(-1).isoformat())
        self.assertIn("before the project's planned start", res.data["errors"]["start_date"][0])
        res = self.create(start_date=None, deadline=at(-1).isoformat())
        self.assertIn("before the project's planned start", res.data["errors"]["deadline"][0])
        res = self.create(deadline=at(31).isoformat())
        self.assertIn("after the project's planned end", res.data["errors"]["deadline"][0])
        self.assertIn("confirm_after_end", res.data["errors"])
        self.assertEqual(self.create(deadline=at(31).isoformat(), confirm_after_end=True).status_code, 201)
        res = self.create(start_date=(TODAY + datetime.timedelta(days=5)).isoformat(), deadline=at(2).isoformat())
        self.assertEqual(res.data["errors"]["deadline"], ["The deadline cannot be before the task's planned start."])

    def test_estimated_hours_above_zero_reported_with_the_deadline(self):
        res = self.create(estimated_hours="0", deadline=at(-1).isoformat())
        self.assertEqual(set(res.data["errors"]), {"estimated_hours", "deadline"})

    def test_assignee_is_an_active_project_employee_of_the_branch_and_joins_the_team(self):
        seller = Employee.objects.get(user=make_user("seller", "sales", [self.a]))
        far = Employee.objects.get(user=make_user("far", "project_employee", [self.b]))
        self.assertIn("Project department", self.create(assigned_employee=str(seller.id)).data["errors"]["assigned_employee"][0])
        self.assertIn("different branch", self.create(assigned_employee=str(far.id)).data["errors"]["assigned_employee"][0])
        Employee.objects.filter(pk=self.dev.pk).update(status="suspended")
        self.assertIn("active", self.create().data["errors"]["assigned_employee"][0])
        Employee.objects.filter(pk=self.dev.pk).update(status="active")
        body(self.create(), 201)
        self.assertTrue(ProjectMember.objects.filter(project=self.project, employee=self.dev).exists())

    def test_the_assignee_is_notified_and_sees_it_in_my_tasks(self):
        body(self.create(), 201)
        n = Notification.objects.get(recipient=self.dev_user, kind="task_assigned")
        when = timezone.localtime(at(10, 14, 30)).strftime("%b %d, %Y 14:30").replace(" 0", " ")
        self.assertEqual(n.title, "New task: Build API")
        self.assertIn(f"Deadline {when}", n.message)
        self.assertIn("(To do)", n.message)
        rows = body(api_client(self.dev_user).get("/api/v1/tasks/", {"mine": "true"}))["results"]
        self.assertEqual([(r["title"], r["stage_name"], r["is_overdue"], r["deadline"] is not None) for r in rows],
                         [("Build API", "To do", False, True)])

    def test_overdue_means_the_deadline_passed_even_earlier_today(self):
        t = Task.objects.get(pk=body(self.create(), 201)["id"])
        t.deadline = timezone.now() - datetime.timedelta(minutes=5)
        t.save()
        self.assertTrue(body(self.pm.get(f"/api/v1/tasks/{t.id}/"))["is_overdue"])
        self.assertEqual(body(self.pm.get("/api/v1/tasks/", {"overdue": "true"}))["count"], 1)
        Task.objects.filter(pk=t.pk).update(status="completed")
        self.assertEqual(body(self.pm.get("/api/v1/tasks/", {"overdue": "true"}))["count"], 0)

    def test_time_budget_counts_approved_timesheets_only(self):
        t = Task.objects.get(pk=body(self.create(), 201)["id"])
        for hours, status in (("3", "approved"), ("2", "approved"), ("4", "submitted"), ("1", "rejected")):
            Timesheet.objects.create(employee=self.dev, project=self.project, task=t, work_date=TODAY,
                                     hours=Decimal(hours), description="x", status=status)
        self.assertEqual(Decimal(str(body(self.pm.get(f"/api/v1/tasks/{t.id}/"))["logged_hours"])), Decimal("5"))
        budget = body(self.pm.get(f"/api/v1/projects/{self.project.id}/time-budget/"))
        self.assertEqual((Decimal(str(budget["estimated_hours"])), Decimal(str(budget["logged_hours"])), Decimal(str(budget["remaining_hours"]))),
                         (Decimal("12"), Decimal("5"), Decimal("7")))


class DeadlineMigrationTests(TransactionTestCase):
    """0006: existing tasks get their due date at 17:00 local as the deadline."""
    BEFORE, AFTER = [("projects", "0005_project_stages")], [("projects", "0006_task_deadline")]

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def test_due_dates_become_deadlines_at_five_pm(self):
        old = self.migrate(self.BEFORE)
        get = old.get_model
        org = get("organizations", "Organization").objects.create(name="Acme", company_code="ACME")
        branch = get("branches", "Branch").objects.create(organization=org, name="A", branch_code="A")
        client = get("crm", "Client").objects.create(name="C", email="c@x.com", branch=branch)
        project = get("projects", "Project").objects.create(project_code="P-1", name="Old", client=client, branch=branch,
                                                            status="active", start_date=TODAY, end_date=TODAY)
        get("projects", "Task").objects.create(project=project, title="Old task", due_date=datetime.date(2026, 12, 3))
        new = self.migrate(self.AFTER)
        task = new.get_model("projects", "Task").objects.get(title="Old task")
        local = timezone.localtime(task.deadline)
        self.assertEqual((local.date(), local.hour, local.minute), (datetime.date(2026, 12, 3), 17, 0))
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())
