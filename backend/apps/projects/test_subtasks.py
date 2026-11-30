"""Subtasks: one level, inherit from the task, deadline not after the task's, ticked by the PM or their assignee,
progress on the task, closing the task with open subtasks needs the PM's confirmation, invoices group by task."""
import datetime
from decimal import Decimal
from django.test import TestCase
from django.utils import timezone
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.finance import services as finance
from apps.hr.models import Employee
from apps.organizations.models import Organization
from apps.timesheets.models import Timesheet
from . import services
from .models import Task

TODAY = timezone.localdate()


def at(days, hour=10):
    return timezone.make_aware(datetime.datetime.combine(TODAY + datetime.timedelta(days=days), datetime.time(hour)))


def body(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    d = res.data
    return d["data"] if isinstance(d, dict) and "success" in d else d


class SubtaskTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.pm_user = make_user("pm", "project_manager", [self.a])
        self.pm = api_client(self.pm_user)
        self.dev_user, self.dev2_user = make_user("dev", "project_employee", [self.a]), make_user("dev2", "project_employee", [self.a])
        self.dev, self.dev2 = Employee.objects.get(user=self.dev_user), Employee.objects.get(user=self.dev2_user)
        self.dev_c = api_client(self.dev_user)
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        p = services.create_handover_project("Portal", client, self.a, 1000, "", self.pm_user)
        self.project = services.plan_project(p, self.pm_user, TODAY, TODAY + datetime.timedelta(days=30))
        services.change_project_status(self.project, "active", self.pm_user)
        self.task = Task.objects.get(pk=body(self.pm.post("/api/v1/tasks/", {
            "project": str(self.project.id), "title": "Build API", "start_date": TODAY.isoformat(), "deadline": at(10, 17).isoformat(),
            "estimated_hours": "20", "assigned_employee": str(self.dev.id)}, format="json"), 201)["id"])
        self.done_stage = self.project.stages.get(status="completed")

    def sub(self, title="Endpoints", **over):
        data = {"parent": str(self.task.id), "title": title, "deadline": at(5).isoformat(), "estimated_hours": "4", **over}
        return self.pm.post("/api/v1/tasks/", data, format="json")

    def test_a_subtask_inherits_from_its_task_and_shows_as_progress(self):
        s = body(self.sub(), 201)
        self.assertEqual((s["project"], s["assigned_employee"], s["start_date"], s["stage"], s["parent_title"]),
                         (self.project.id, self.dev.id, TODAY.isoformat(), None, "Build API"))
        other = body(self.sub("Docs", assigned_employee=str(self.dev2.id)), 201)
        self.assertEqual(other["assigned_employee"], self.dev2.id)
        t = body(self.pm.get(f"/api/v1/tasks/{self.task.id}/"))
        self.assertEqual((t["subtasks_done"], t["subtasks_total"]), (0, 2))
        body(self.pm.post(f"/api/v1/tasks/{s['id']}/done/", {"done": True}, format="json"))
        board = body(self.pm.get(f"/api/v1/projects/{self.project.id}/board/"))
        cards = [c for col in board["stages"] for c in col["cards"]]
        self.assertEqual([(c["title"], c["subtasks_done"], c["subtasks_total"]) for c in cards], [("Build API", 1, 2)])   # no subtask cards
        rows = body(self.pm.get("/api/v1/tasks/", {"parent": str(self.task.id)}))["results"]
        self.assertEqual(sorted(r["title"] for r in rows), ["Docs", "Endpoints"])

    def test_one_level_deadline_not_after_the_task_and_hours(self):
        s = body(self.sub(), 201)
        self.assertIn("parent", self.pm.post("/api/v1/tasks/", {"parent": s["id"], "title": "Deeper", "deadline": at(2).isoformat(),
                                                                "estimated_hours": "1"}, format="json").data["errors"])
        res = self.sub(deadline=at(10, 18).isoformat())
        self.assertIn("cannot be after its task's deadline", res.data["errors"]["deadline"][0])
        self.assertIn("estimated_hours", self.sub(estimated_hours="0").data["errors"])
        self.assertIn("stage", self.sub(stage=str(self.done_stage.id)).data["errors"])
        self.assertIn("stage", self.pm.post(f"/api/v1/tasks/{s['id']}/move/", {"stage": str(self.done_stage.id)}, format="json").data["errors"])

    def test_the_assignee_ticks_own_subtasks_only(self):
        mine = body(self.sub(), 201)
        theirs = body(self.sub("Docs", assigned_employee=str(self.dev2.id)), 201)
        self.assertEqual(body(self.dev_c.post(f"/api/v1/tasks/{mine['id']}/done/", {"done": True}, format="json"))["status"], "completed")
        self.assertEqual(body(self.dev_c.post(f"/api/v1/tasks/{mine['id']}/done/", {"done": False}, format="json"))["status"], "todo")
        self.assertEqual(self.dev_c.post(f"/api/v1/tasks/{theirs['id']}/done/", {"done": True}, format="json").status_code, 404)
        res = self.dev_c.post(f"/api/v1/tasks/{self.task.id}/done/", {"done": True}, format="json")
        self.assertIn("Only subtasks", res.data["errors"]["done"][0])
        rows = body(self.dev_c.get("/api/v1/tasks/", {"mine": "true"}))["results"]
        self.assertEqual(sorted((r["title"], r["parent_title"]) for r in rows), [("Build API", None), ("Endpoints", "Build API")])

    def test_closing_a_task_with_open_subtasks_needs_the_pm_to_confirm(self):
        s1, s2 = body(self.sub(), 201), body(self.sub("Docs"), 201)
        body(self.pm.post(f"/api/v1/tasks/{s1['id']}/done/", {"done": True}, format="json"))
        res = self.pm.post(f"/api/v1/tasks/{self.task.id}/move/", {"stage": str(self.done_stage.id)}, format="json")
        self.assertEqual(res.data["errors"]["subtasks"][0][:33], "1 subtask(s) are still open. Tick")
        for status in ("in_progress", "review"):
            body(self.pm.post(f"/api/v1/tasks/{self.task.id}/status/", {"status": status}, format="json"))
        self.assertIn("subtasks", self.pm.post(f"/api/v1/tasks/{self.task.id}/status/", {"status": "completed"}, format="json").data["errors"])
        body(self.pm.post(f"/api/v1/tasks/{self.task.id}/move/", {"stage": str(self.done_stage.id), "confirm_open_subtasks": True}, format="json"))
        self.assertEqual(set(Task.objects.filter(pk__in=[self.task.id, s2["id"]]).values_list("status", flat=True)), {"completed"})

    def test_delete_only_subtasks_without_timesheets_by_the_pm(self):
        s = body(self.sub(), 201)
        self.assertEqual(self.dev_c.delete(f"/api/v1/tasks/{s['id']}/").status_code, 403)
        self.assertIn("only subtasks", self.pm.delete(f"/api/v1/tasks/{self.task.id}/").data["errors"]["task"][0])
        Timesheet.objects.create(employee=self.dev, project=self.project, task_id=s["id"], work_date=TODAY, hours=1, description="x")
        self.assertIn("timesheets", self.pm.delete(f"/api/v1/tasks/{s['id']}/").data["errors"]["task"][0])
        t = body(self.sub("Spare"), 201)
        self.assertEqual(self.pm.delete(f"/api/v1/tasks/{t['id']}/").status_code, 200)

    def test_timesheets_on_subtasks_count_for_the_task_and_invoice_on_its_line(self):
        s = Task.objects.get(pk=body(self.sub(), 201)["id"])
        sheets = [Timesheet.objects.create(employee=self.dev, project=self.project, task=t, work_date=TODAY, hours=Decimal(h),
                                           description="x", status="approved") for t, h in ((self.task, "3"), (s, "2"))]
        self.assertEqual(Decimal(str(body(self.pm.get(f"/api/v1/tasks/{self.task.id}/"))["logged_hours"])), Decimal("5"))
        self.assertEqual(Decimal(str(body(self.pm.get(f"/api/v1/tasks/{s.id}/"))["logged_hours"])), Decimal("2"))
        fin = make_user("fin", "finance", [self.a])
        inv = finance.create_invoice(fin, [x.id for x in sheets], Decimal("50"), project=self.project,
                                     due_date=TODAY + datetime.timedelta(days=30))
        self.assertEqual([(i.description, i.quantity) for i in inv.items.all()],
                         [("Build API (2 approved timesheet entries)", Decimal("5.00"))])
