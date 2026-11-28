import datetime
from django.test import TestCase
from django.utils import timezone
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.organizations.models import Organization
from .models import Activity, Opportunity

TODAY = timezone.localdate()


def wrapped(res, code=200):
    assert res.status_code == code, (res.status_code, res.data)
    return res.data["data"] if isinstance(res.data, dict) and "success" in res.data else res.data


class ActivityTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("seller", "sales", [self.a])
        self.colleague = make_user("colleague", "sales", [self.a])
        self.s = api_client(self.seller)
        self.opp = Opportunity.objects.create(name="Deal", contact_name="C", contact_email="c@x.com", contact_phone="+252 61",
                                              expected_revenue=100, branch=self.a, owner=self.seller)

    def schedule(self, client=None, **over):
        body = {"opportunity": str(self.opp.id), "type": "call", "summary": "Call about the proposal",
                "due_date": str(TODAY + datetime.timedelta(days=2)), **over}
        return (client or self.s).post("/api/v1/activities/", body, format="json")

    def test_schedule_defaults_to_me_and_is_audited(self):
        act = wrapped(self.schedule(), 201)
        self.assertEqual((act["status"], act["assigned_to"], act["created_by"]), ("planned", self.seller.id, self.seller.id))
        self.assertTrue(AuditLog.objects.filter(record_type="activity", action="create", module="crm").exists())

    def test_field_validation(self):
        res = self.schedule(summary="", due_date=str(TODAY - datetime.timedelta(days=1)))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data["errors"]), {"summary", "due_date"})
        self.assertEqual(self.schedule(due_date=None).status_code, 201)                # due date is optional
        pm = make_user("pm", "project_manager", [self.a])
        self.assertIn("assigned_to", self.schedule(assigned_to=str(pm.id)).data["errors"])
        other_branch = make_user("sales_b", "sales", [self.b])
        self.assertIn("assigned_to", self.schedule(assigned_to=str(other_branch.id)).data["errors"])
        self.assertEqual(wrapped(self.schedule(assigned_to=str(self.colleague.id)), 201)["assigned_to"], self.colleague.id)

    def test_done_then_cannot_delete_but_planned_can_be_deleted(self):
        done = wrapped(self.schedule(), 201)
        res = wrapped(self.s.post(f"/api/v1/activities/{done['id']}/done/"))
        self.assertEqual(res["status"], "done")
        self.assertIsNotNone(res["done_at"])
        self.assertEqual(self.s.post(f"/api/v1/activities/{done['id']}/done/").status_code, 400)
        self.assertEqual(self.s.delete(f"/api/v1/activities/{done['id']}/").status_code, 400)
        planned = wrapped(self.schedule(), 201)
        self.assertEqual(self.s.delete(f"/api/v1/activities/{planned['id']}/").status_code, 200)
        self.assertFalse(Activity.objects.filter(pk=planned["id"]).exists())
        self.assertTrue(AuditLog.objects.filter(record_type="activity", action="delete").exists())
        self.assertTrue(AuditLog.objects.filter(record_type="activity", action="status_change").exists())

    def test_branch_isolation(self):
        act = wrapped(self.schedule(), 201)
        other = api_client(make_user("sales_b", "sales", [self.b]))
        self.assertEqual(other.get(f"/api/v1/activities/{act['id']}/").status_code, 404)
        self.assertEqual(other.post(f"/api/v1/activities/{act['id']}/done/").status_code, 404)
        self.assertEqual(other.delete(f"/api/v1/activities/{act['id']}/").status_code, 404)
        self.assertEqual(other.get("/api/v1/activities/").data["count"], 0)
        self.assertIn("opportunity", self.schedule(client=other).data["errors"])       # cannot schedule on it

    def test_only_sales_and_super_admin(self):
        act = wrapped(self.schedule(), 201)
        for role in ("hr", "finance", "project_manager", "employee"):
            c = api_client(make_user(f"u_{role}", role, [self.a]))
            with self.subTest(role=role):
                self.assertEqual(c.get("/api/v1/activities/").status_code, 403)
                self.assertEqual(self.schedule(client=c).status_code, 403)
                self.assertEqual(c.post(f"/api/v1/activities/{act['id']}/done/").status_code, 403)
                self.assertEqual(c.delete(f"/api/v1/activities/{act['id']}/").status_code, 403)
        admin = api_client(make_user("root", "super_admin", []))
        self.assertEqual(admin.post(f"/api/v1/activities/{act['id']}/done/").status_code, 200)

    def test_lost_opportunity_takes_no_new_activities(self):
        Opportunity.objects.filter(pk=self.opp.pk).update(stage="lost")
        self.assertIn("opportunity", self.schedule().data["errors"])

    def test_card_shows_the_next_planned_activity_and_overdue_flag(self):
        later = wrapped(self.schedule(summary="Later", due_date=str(TODAY + datetime.timedelta(days=5))), 201)
        wrapped(self.schedule(summary="Sooner", due_date=str(TODAY + datetime.timedelta(days=1))), 201)
        card = self.s.get("/api/v1/opportunities/board/").data["data"]["columns"][0]["cards"][0]
        self.assertEqual((card["next_activity"]["summary"], card["next_activity"]["overdue"]), ("Sooner", False))
        Activity.objects.filter(summary="Sooner").update(due_date=TODAY - datetime.timedelta(days=1))
        card = self.s.get(f"/api/v1/opportunities/{self.opp.id}/").data
        self.assertTrue(card["next_activity"]["overdue"])
        Activity.objects.exclude(pk=later["id"]).update(status="done")
        self.assertEqual(self.s.get(f"/api/v1/opportunities/{self.opp.id}/").data["next_activity"]["summary"], "Later")

    def test_dashboard_counts_my_activities_due_today_and_overdue(self):
        wrapped(self.schedule(due_date=str(TODAY)), 201)
        wrapped(self.schedule(due_date=str(TODAY)), 201)
        overdue = wrapped(self.schedule(), 201)
        Activity.objects.filter(pk=overdue["id"]).update(due_date=TODAY - datetime.timedelta(days=3))
        wrapped(self.schedule(due_date=str(TODAY), assigned_to=str(self.colleague.id)), 201)     # not mine
        k = wrapped(self.s.get("/api/v1/dashboard/sales/"))["kpis"]
        self.assertEqual((k["my_activities_due_today"], k["my_activities_overdue"]), (2, 1))
