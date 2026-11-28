import datetime
from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client, Opportunity
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from .models import Quote, SalesOrder

FUTURE = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()


def data(res):
    return res.data["data"] if isinstance(res.data, dict) and "success" in res.data else res.data


class SalesTeamTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.ali_u, self.bea_u = make_user("ali", "sales", [self.a]), make_user("bea", "sales", [self.a])
        self.boss_u, self.boss2_u = make_user("boss", "sales_manager", [self.a]), make_user("boss2", "sales_manager", [self.a])
        self.ali, self.bea, self.boss, self.boss2 = map(api_client, (self.ali_u, self.bea_u, self.boss_u, self.boss2_u))
        self.admin = api_client(make_user("root", "super_admin", []))
        self.client_rec = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)

    def opp(self, client, name):
        res = client.post("/api/v1/opportunities/", {"name": name, "contact_name": "C", "contact_email": f"{name}@x.com",
                          "contact_phone": "+252 61 111", "expected_revenue": "100"}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data["id"]

    def quote(self, client, **over):
        res = client.post("/api/v1/quotes/", {"client": str(self.client_rec.id), "branch": str(self.a.id), "valid_until": FUTURE,
                          "items": [{"description": "Work", "quantity": "1", "unit_price": "500"}], **over}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return data(res)

    def test_salesperson_is_set_by_the_server_listed_and_filterable(self):
        q = self.quote(self.ali, salesperson=str(self.bea_u.id))         # cannot be injected
        self.assertEqual((q["salesperson"], q["salesperson_name"]), (self.ali_u.id, "ali"))
        self.quote(self.bea)
        rows = self.boss.get("/api/v1/quotes/", {"salesperson": str(self.ali_u.id)}).data["results"]
        self.assertEqual([r["quote_number"] for r in rows], [q["quote_number"]])
        self.assertEqual(self.boss.get(f"/api/v1/quotes/{q['id']}/").data["salesperson_name"], "ali")

    def test_employees_see_only_their_own_opportunities_and_quotations(self):
        mine, theirs = self.opp(self.ali, "mine"), self.opp(self.bea, "theirs")
        qa, qb = self.quote(self.ali), self.quote(self.bea)
        names = lambda c: {o["name"] for o in c.get("/api/v1/opportunities/").data["results"]}
        self.assertEqual(names(self.ali), {"mine"})
        self.assertEqual(names(self.boss), {"mine", "theirs"})                           # the manager sees the branch
        board = self.ali.get("/api/v1/opportunities/board/").data["data"]
        self.assertEqual(sum(c["count"] for c in board["columns"]), 1)
        self.assertEqual(self.ali.get(f"/api/v1/opportunities/{theirs}/").status_code, 404)
        self.assertEqual(self.ali.patch(f"/api/v1/opportunities/{theirs}/", {"priority": 5}, format="json").status_code, 404)
        self.assertEqual({q["id"] for q in self.ali.get("/api/v1/quotes/").data["results"]}, {qa["id"]})
        self.assertEqual(self.ali.get(f"/api/v1/quotes/{qb['id']}/").status_code, 404)
        self.assertEqual(self.boss.get("/api/v1/quotes/").data["count"], 2)
        self.assertEqual(mine in {o["id"] for o in self.boss.get("/api/v1/opportunities/").data["results"]}, True)

    def test_employee_cannot_give_an_opportunity_away_but_the_manager_can(self):
        res = self.ali.post("/api/v1/opportunities/", {"name": "x", "contact_name": "C", "contact_email": "x@x.com",
                            "contact_phone": "+252 61 111", "expected_revenue": "1", "owner": str(self.bea_u.id)}, format="json")
        self.assertIn("owner", res.data["errors"])
        res = self.boss.post("/api/v1/opportunities/", {"name": "y", "contact_name": "C", "contact_email": "y@x.com",
                             "contact_phone": "+252 61 111", "expected_revenue": "1", "owner": str(self.bea_u.id)}, format="json")
        self.assertEqual(res.status_code, 201)
        self.assertEqual(Opportunity.objects.get(name="y").owner_id, self.bea_u.id)

    def test_activities_follow_the_opportunity(self):
        theirs = self.opp(self.bea, "theirs")
        res = self.ali.post("/api/v1/activities/", {"opportunity": theirs, "type": "call", "summary": "x"}, format="json")
        self.assertEqual(res.status_code, 400)
        act = data(self.bea.post("/api/v1/activities/", {"opportunity": theirs, "type": "call", "summary": "Call"}, format="json"))
        self.assertEqual(self.ali.get(f"/api/v1/activities/{act['id']}/").status_code, 404)
        self.assertEqual(self.boss.get(f"/api/v1/activities/{act['id']}/").status_code, 200)

    def test_approval_rules(self):
        q = self.quote(self.ali)
        self.ali.post(f"/api/v1/quotes/{q['id']}/submit/")
        self.assertTrue(Notification.objects.filter(recipient=self.boss_u, kind="quote_submitted").exists())
        self.assertEqual(self.ali.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 403)       # own
        self.assertEqual(self.bea.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 404)       # not visible
        self.assertEqual(self.boss.post(f"/api/v1/quotes/{q['id']}/reject/", {}, format="json").status_code, 400)
        self.assertEqual(self.boss.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 200)
        self.assertEqual(SalesOrder.objects.filter(quote_id=q["id"]).count(), 1)                  # hand-over once
        self.assertEqual(self.boss2.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 400)
        self.assertEqual(SalesOrder.objects.count(), 1)

    def test_a_sales_managers_own_quotation_is_confirmed_by_super_admin_only(self):
        q = self.quote(self.boss)
        self.boss.post(f"/api/v1/quotes/{q['id']}/submit/")
        self.assertFalse(Notification.objects.filter(recipient=self.boss2_u, kind="quote_submitted").exists())
        self.assertEqual(self.boss.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 403)
        self.assertEqual(self.boss2.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 403)
        other_branch = api_client(make_user("boss_b", "sales_manager", [self.b]))
        self.assertEqual(other_branch.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 404)
        self.assertEqual(self.admin.post(f"/api/v1/quotes/{q['id']}/approve/").status_code, 200)
        self.assertEqual(Quote.objects.get(pk=q["id"]).status, "approved")

    def test_orders_follow_the_salesperson(self):
        q = self.quote(self.ali)
        self.ali.post(f"/api/v1/quotes/{q['id']}/submit/")
        self.boss.post(f"/api/v1/quotes/{q['id']}/approve/")
        self.assertEqual(self.ali.get("/api/v1/sales-orders/").data["count"], 1)
        self.assertEqual(self.bea.get("/api/v1/sales-orders/").data["count"], 0)
        self.assertEqual(self.boss.get("/api/v1/sales-orders/").data["count"], 1)

    def test_project_and_finance_employees_get_403_on_crm_and_sales(self):
        for role in ("project_employee", "finance_employee"):
            c = api_client(make_user(f"u_{role}", role, [self.a]))
            for method, path in (("get", "/api/v1/opportunities/"), ("get", "/api/v1/opportunities/board/"),
                                 ("get", "/api/v1/leads/"), ("get", "/api/v1/quotes/"), ("post", "/api/v1/quotes/"),
                                 ("get", "/api/v1/activities/"), ("post", "/api/v1/clients/"), ("get", "/api/v1/taxes/"),
                                 ("get", "/api/v1/dashboard/sales/")):
                with self.subTest(role=role, path=path, method=method):
                    self.assertEqual(getattr(c, method)(path, {}, format="json").status_code, 403)
