import datetime
from unittest import mock
from django.test import TestCase
from django.utils import timezone
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.organizations.models import Organization
from .models import Activity, Opportunity


def wrapped(res, code=200):
    assert res.status_code == code, (res.status_code, res.data)
    return res.data["data"] if isinstance(res.data, dict) and "success" in res.data else res.data


def local(day_offset=0, hour=10, minute=0):
    base = timezone.localtime().replace(hour=hour, minute=minute, second=0, microsecond=0)
    return base + datetime.timedelta(days=day_offset)


def frozen(at):
    """Freeze "now" for the services, serializers and filters (they all call django.utils.timezone.now)."""
    return mock.patch("django.utils.timezone.now", return_value=at)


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
                "due_at": (timezone.now() + datetime.timedelta(days=2)).isoformat(), **over}
        return (client or self.s).post("/api/v1/activities/", body, format="json")

    def test_schedule_with_date_and_time_defaults_to_me_and_is_audited(self):
        due = local(1, 14, 30)
        act = wrapped(self.schedule(due_at=due.isoformat()), 201)
        self.assertEqual((act["status"], act["assigned_to"], act["created_by"]), ("planned", self.seller.id, self.seller.id))
        saved = Activity.objects.get(pk=act["id"]).due_at
        self.assertEqual((saved, timezone.localtime(saved).strftime("%H:%M")), (due, "14:30"))
        self.assertTrue(AuditLog.objects.filter(record_type="activity", action="create", module="crm").exists())

    def test_due_date_and_time_cannot_be_in_the_past(self):
        res = self.schedule(summary="", due_at=(timezone.now() - datetime.timedelta(minutes=1)).isoformat())
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data["errors"]), {"summary", "due_at"})          # field errors, reported together
        self.assertEqual(res.data["errors"]["due_at"], ["The due date and time cannot be in the past."])
        earlier_today = timezone.now() - datetime.timedelta(hours=1)
        self.assertIn("due_at", self.schedule(due_at=earlier_today.isoformat()).data["errors"])   # earlier time today
        self.assertIn("due_at", self.schedule(due_at="tomorrow").data["errors"])
        self.assertEqual(self.schedule(due_at=(timezone.now() + datetime.timedelta(minutes=5)).isoformat()).status_code, 201)
        self.assertEqual(self.schedule(due_at=None).status_code, 201)            # still optional in the API

    def test_service_rejects_the_past_too(self):
        from rest_framework.exceptions import ValidationError
        from . import services
        with self.assertRaises(ValidationError) as ctx:
            services.schedule_activity(self.opp, self.seller, "call", "x", timezone.now() - datetime.timedelta(seconds=1))
        self.assertIn("due_at", ctx.exception.detail)

    def test_assignee_rules(self):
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

    def test_card_shows_the_next_planned_activity_with_its_time_and_overdue_flag(self):
        later = wrapped(self.schedule(summary="Later", due_at=local(5, 9).isoformat()), 201)
        wrapped(self.schedule(summary="Sooner", due_at=local(1, 16, 45).isoformat()), 201)
        card = self.s.get("/api/v1/opportunities/board/").data["data"]["columns"][0]["cards"][0]
        nxt = card["next_activity"]
        self.assertEqual((nxt["summary"], nxt["type"], nxt["overdue"]), ("Sooner", "call", False))
        self.assertEqual(timezone.localtime(nxt["due_at"]).strftime("%H:%M"), "16:45")
        Activity.objects.filter(summary="Sooner").update(due_at=timezone.now() - datetime.timedelta(minutes=10))
        card = self.s.get(f"/api/v1/opportunities/{self.opp.id}/").data
        self.assertTrue(card["next_activity"]["overdue"])                       # earlier today counts as overdue
        Activity.objects.exclude(pk=later["id"]).update(status="done")
        self.assertEqual(self.s.get(f"/api/v1/opportunities/{self.opp.id}/").data["next_activity"]["summary"], "Later")


class DueTodayAndOverdueTests(TestCase):
    """The dashboard cards count opportunities with one of my planned activities due later today / overdue,
    and the opportunity list filters return exactly those opportunities."""
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller, self.colleague = make_user("seller", "sales", [self.a]), make_user("colleague", "sales", [self.a])
        self.boss = make_user("boss", "sales_manager", [self.a])
        self.now = local(0, 10)                                            # today 10:00 local, frozen in the tests

        def opp(name, owner, branch=None):
            return Opportunity.objects.create(name=name, contact_name="C", contact_email="c@x.com", contact_phone="+252 61",
                                              expected_revenue=100, branch=branch or self.a, owner=owner)

        def act(o, who, due, status="planned"):
            return Activity.objects.create(opportunity=o, summary="s", type="call", assigned_to=who, due_at=due, status=status)

        self.o1, self.o2, self.o3 = opp("two today", self.seller), opp("one today", self.seller), opp("late", self.seller)
        self.o4 = opp("colleague's deal", self.colleague)
        self.o5 = opp("other branch", self.seller, self.b)
        act(self.o1, self.seller, local(0, 15))
        act(self.o1, self.seller, local(0, 17, 30))      # two today on one opportunity: counted once
        act(self.o2, self.seller, local(0, 23, 59))
        act(self.o2, self.seller, local(0, 11), status="done")
        act(self.o3, self.seller, local(0, 8))            # earlier today: overdue, not "today"
        act(self.o3, self.seller, local(-3, 9))
        act(self.o4, self.seller, local(0, 12))           # mine, on a colleague's opportunity
        act(self.o4, self.colleague, local(-1, 9))        # the colleague's own overdue one
        act(self.o5, self.seller, local(0, 12))           # a branch the seller cannot see
        act(self.o1, self.seller, local(1, 9))            # tomorrow: neither

    def names(self, client, **params):
        rows = wrapped(client.get("/api/v1/opportunities/", params))
        return rows["count"], {r["name"] for r in rows["results"]}

    def test_today_and_overdue_never_overlap(self):
        from . import services
        with frozen(self.now):
            today = set(services.due_activities("today").values_list("pk", flat=True))
            overdue = set(services.due_activities("overdue").values_list("pk", flat=True))
        self.assertFalse(today & overdue)
        self.assertEqual((len(today), len(overdue)), (5, 3))

    def test_sales_employee_card_equals_the_filtered_list(self):
        s = api_client(self.seller)
        with frozen(self.now):
            data = wrapped(s.get("/api/v1/dashboard/sales/"))
            links = data["drilldown"]
            today = self.names(s, **links["my_activities_due_today"]["params"])
            overdue = self.names(s, **links["my_activities_overdue"]["params"])
        self.assertEqual(today, (2, {"two today", "one today"}))        # the colleague's deal is not visible to them
        self.assertEqual(overdue, (1, {"late"}))
        self.assertEqual((data["kpis"]["my_activities_due_today"], data["kpis"]["my_activities_overdue"]), (2, 1))
        self.assertEqual((links["my_activities_due_today"]["path"], links["my_activities_due_today"]["view"]),
                         ("/crm/opportunities", {"view": "list"}))

    def test_sales_manager_sees_the_branch_but_counts_only_their_own_activities(self):
        Activity.objects.create(opportunity=self.o2, summary="boss call", type="call", assigned_to=self.boss,
                                due_at=local(0, 16))
        b = api_client(self.boss)
        with frozen(self.now):
            kpis = wrapped(b.get("/api/v1/dashboard/sales/"))["kpis"]
            mine = self.names(b, activity_due="today", activity_mine="true")
            all_today = self.names(b, activity_due="today")
            all_overdue = self.names(b, activity_due="overdue")
        self.assertEqual((kpis["my_activities_due_today"], mine), (1, (1, {"one today"})))
        self.assertEqual(all_today, (3, {"two today", "one today", "colleague's deal"}))
        self.assertEqual(all_overdue, (2, {"late", "colleague's deal"}))

    def test_branch_param_invalid_values_and_the_board(self):
        s = api_client(self.seller)
        with frozen(self.now):
            self.assertEqual(self.names(s, activity_due="today", branch=str(self.b.id))[0], 0)
            self.assertEqual(s.get("/api/v1/opportunities/", {"activity_due": "someday"}).status_code, 400)
            self.assertEqual(self.names(s, activity_mine="true")[0], 3)     # any planned activity of mine, visible to me
            board = wrapped(s.get("/api/v1/opportunities/board/", {"activity_due": "overdue"}))
        self.assertEqual(sum(c["count"] for c in board["columns"]), 1)       # the board honours the filter too
