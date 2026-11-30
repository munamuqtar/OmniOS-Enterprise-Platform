"""Planning: a hand-over project starts "To plan" without dates; a PM of the branch sets both before work starts."""
import datetime
from django.test import TestCase
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.hr.models import Employee
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from . import services
from .models import Project

TODAY = datetime.date.today()


def iso(n):
    return (TODAY + datetime.timedelta(days=n)).isoformat()


def body(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    d = res.data
    return d["data"] if isinstance(d, dict) and "success" in d else d


class PlanningTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.pm_user = make_user("pm", "project_manager", [self.a])
        self.pm = api_client(self.pm_user)
        self.pm_b = api_client(make_user("pm_b", "project_manager", [self.b]))
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        self.project = services.create_handover_project("Portal", client, self.a, 1000, "From Q-1", self.pm_user)
        self.dev = make_user("dev", "project_employee", [self.a])
        self.emp = Employee.objects.get(user=self.dev)

    def plan(self, client=None, **over):
        data = {"start_date": iso(1), "end_date": iso(60), **over}
        return (client or self.pm).post(f"/api/v1/projects/{self.project.id}/plan/", data, format="json")

    def test_hand_over_starts_to_plan_without_dates(self):
        p = body(self.pm.get(f"/api/v1/projects/{self.project.id}/"))
        self.assertEqual((p["status"], p["start_date"], p["end_date"], p["needs_planning"]), ("to_plan", None, None, True))
        listed = body(self.pm.get("/api/v1/projects/handovers/", {"needs_planning": 1}))
        self.assertEqual([r["id"] for r in listed], [])                    # no sales order in this test: not a hand-over row
        self.assertEqual(body(self.pm.get("/api/v1/projects/", {"status": "to_plan"}))["count"], 1)

    def test_no_tasks_and_no_activation_without_both_dates(self):
        res = self.pm.post("/api/v1/tasks/", {"project": str(self.project.id), "title": "T", "start_date": iso(1),
                           "due_date": iso(5), "estimated_hours": "4"}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Set the planned start and end dates", res.data["errors"]["project"][0])
        for status in ("active", "planned"):
            res = self.pm.post(f"/api/v1/projects/{self.project.id}/status/", {"status": status}, format="json")
            self.assertEqual(res.status_code, 400, status)
        Project.objects.filter(pk=self.project.pk).update(start_date=TODAY)          # one date is not enough
        self.project.refresh_from_db()
        self.assertFalse(services.is_planned(self.project))

    def test_both_dates_required_and_end_not_before_start(self):
        res = self.plan(start_date=None, end_date=None)
        self.assertEqual(set(res.data["errors"]), {"start_date", "end_date"})
        res = self.plan(start_date=iso(10), end_date=iso(9))
        self.assertEqual(res.data["errors"]["end_date"], ["The planned end cannot be before the planned start."])
        self.assertEqual(self.plan(start_date="next week").status_code, 400)
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, "to_plan")

    def test_plan_sets_dates_manager_notes_and_is_audited(self):
        p = body(self.plan(notes="Kick-off with the client"))
        self.assertEqual((p["status"], p["start_date"], p["end_date"], p["manager"], p["planning_notes"], p["needs_planning"]),
                         ("planned", iso(1), iso(60), self.pm_user.id, "Kick-off with the client", False))
        entry = AuditLog.objects.get(record_type="project", action="status_change", record_id=str(self.project.id))
        self.assertEqual((entry.old_values["status"], entry.new_values["status"], entry.new_values["end_date"]), ("to_plan", "planned", iso(60)))
        self.assertEqual(body(self.pm.post(f"/api/v1/projects/{self.project.id}/status/", {"status": "active"}, format="json"))["status"], "active")
        again = body(self.plan(start_date=iso(2), end_date=iso(90)))                # re-planning keeps the status
        self.assertEqual((again["status"], again["end_date"]), ("active", iso(90)))

    def test_only_a_project_manager_of_the_branch_plans(self):
        self.assertEqual(self.plan(client=self.pm_b).status_code, 404)             # other branch: not visible
        for role in ("sales_manager", "finance", "hr", "employee", "project_employee"):
            c = api_client(make_user(f"u_{role}", role, [self.a]))
            with self.subTest(role=role):
                self.assertIn(self.plan(client=c).status_code, (403, 404))
        other_pm = make_user("pm2", "project_manager", [self.b])
        res = self.plan(manager=str(other_pm.id))                                   # manager from another branch
        self.assertIn("manager", res.data["errors"])
        admin = api_client(make_user("root", "super_admin", []))
        self.assertEqual(self.plan(client=admin, manager=str(self.pm_user.id)).status_code, 200)

    def test_the_pm_notification_asks_to_plan(self):
        from apps.notifications import events
        Notification.objects.all().delete()
        from types import SimpleNamespace
        order = SimpleNamespace(branch_id=self.a.id, client=self.project.client, quote=SimpleNamespace(quote_number="Q-1"),
                                total=1, currency="USD")
        events.order_handed_over(order, self.project, SimpleNamespace(number="FO-1"), self.dev)
        n = Notification.objects.get(recipient=self.pm_user)
        self.assertEqual(n.title, f"New project to plan: {self.project.project_code}")
        self.assertIn("set its planned start and end dates", n.message)
