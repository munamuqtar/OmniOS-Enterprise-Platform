import datetime
from decimal import Decimal
from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import make_user, api_client
from apps.crm.models import Client
from apps.organizations.models import Organization
from .models import Quote

FUTURE = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()

class QuoteTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("seller", "sales", [self.a])
        self.manager = make_user("mgr", "sales_manager", [self.a])
        self.a.manager = self.manager
        self.a.save()
        self.client_rec = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        self.s = api_client(self.seller)
        self.m = api_client(self.manager)

    def _payload(self, **over):
        p = {"client": str(self.client_rec.id), "branch": str(self.a.id), "currency": "USD",
             "valid_until": FUTURE, "discount": "10.00", "tax_rate": "10.00",
             "items": [{"description": "Dev", "quantity": "2", "unit_price": "100.00"},
                       {"description": "Support", "quantity": "1", "unit_price": "50.00"}]}
        p.update(over)
        return p

    def _create(self, **over):
        return self.s.post("/api/v1/quotes/", self._payload(**over), format="json")

    def test_server_side_totals(self):
        res = self._create()
        self.assertEqual(res.status_code, 201)
        d = res.data["data"]
        # subtotal 250, minus 10 discount = 240, tax 10% = 24, total 264
        self.assertEqual(Decimal(d["subtotal"]), Decimal("250.00"))
        self.assertEqual(Decimal(d["tax"]), Decimal("24.00"))
        self.assertEqual(Decimal(d["total"]), Decimal("264.00"))
        self.assertTrue(d["quote_number"].startswith("QT-"))

    def test_client_cannot_inject_total(self):
        res = self._create(total="1.00", subtotal="1.00")
        self.assertEqual(Decimal(res.data["data"]["total"]), Decimal("264.00"))


    def test_discount_cannot_exceed_subtotal(self):
        self.assertEqual(self._create(discount="999.00").status_code, 400)

    def test_requires_items_and_quantity_positive(self):
        self.assertEqual(self._create(items=[]).status_code, 400)
        bad = [{"description": "x", "quantity": "0", "unit_price": "5"}]
        self.assertEqual(self._create(items=bad).status_code, 400)

    def test_cannot_create_in_other_branch(self):
        self.assertEqual(self._create(branch=str(self.b.id)).status_code, 400)

    def test_sales_cannot_approve_own_quote(self):
        qid = self._create().data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        res = self.s.post(f"/api/v1/quotes/{qid}/approve/")
        self.assertEqual(res.status_code, 403)

    def test_non_manager_sales_cannot_approve(self):
        other = api_client(make_user("other", "sales", [self.a]))
        qid = self._create().data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        self.assertEqual(other.post(f"/api/v1/quotes/{qid}/approve/").status_code, 404)    # another salesperson's quote is invisible
        boss_b = api_client(make_user("boss_b", "sales_manager", [self.b]))
        self.assertEqual(boss_b.post(f"/api/v1/quotes/{qid}/approve/").status_code, 404)  # another branch's manager

    def test_manager_approves_and_history_recorded(self):
        qid = self._create().data["data"]["id"]
        self.assertEqual(self.s.post(f"/api/v1/quotes/{qid}/submit/").status_code, 200)
        res = self.m.post(f"/api/v1/quotes/{qid}/approve/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["data"]["status"], "approved")
        hist = self.m.get(f"/api/v1/quotes/{qid}/approvals/")
        self.assertEqual(len(hist.data["data"]), 2)   # submitted + approved

    def test_reject_needs_reason_then_fix_and_resubmit(self):
        qid = self._create().data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        self.assertEqual(self.m.post(f"/api/v1/quotes/{qid}/reject/", {}, format="json").status_code, 400)
        self.assertEqual(self.m.post(f"/api/v1/quotes/{qid}/reject/", {"reason": "Too high"},
                                     format="json").status_code, 200)
        self.assertEqual(self.s.put(f"/api/v1/quotes/{qid}/", self._payload(discount="20.00"),
                                    format="json").status_code, 200)
        self.assertEqual(self.s.post(f"/api/v1/quotes/{qid}/submit/").status_code, 200)
        self.assertEqual(Quote.objects.get(pk=qid).revision, 2)

    def test_cannot_edit_pending_or_approved_quote(self):
        qid = self._create().data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        self.assertEqual(self.s.put(f"/api/v1/quotes/{qid}/", self._payload(), format="json").status_code, 400)

    def test_confirmed_quote_with_an_order_cannot_be_revised(self):
        qid = self._create().data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        self.m.post(f"/api/v1/quotes/{qid}/approve/")
        self.assertEqual(self.s.post(f"/api/v1/quotes/{qid}/revise/").status_code, 400)

    def test_finance_read_only_hr_blocked(self):
        self._create()
        fin = api_client(make_user("fin", "finance", [self.a]))
        self.assertEqual(fin.get("/api/v1/quotes/").status_code, 200)
        self.assertEqual(fin.post("/api/v1/quotes/", self._payload(), format="json").status_code, 403)
        hr = api_client(make_user("hr1", "hr", [self.a]))
        self.assertEqual(hr.get("/api/v1/quotes/").status_code, 403)

    def _approved_quote(self, **over):
        qid = self._create(**over).data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        self.m.post(f"/api/v1/quotes/{qid}/approve/")
        return qid

    def test_confirmation_hands_over_once(self):
        from apps.finance.models import FinanceOrder
        from apps.projects.models import Project
        from .models import SalesOrder
        qid = self._approved_quote()
        q = Quote.objects.get(pk=qid)
        order = SalesOrder.objects.get(quote=q)
        self.assertEqual((order.total, order.lines.count(), order.status), (Decimal("264.00"), 2, "confirmed"))
        project = order.project
        self.assertEqual((project.status, project.manager_id, project.budget, project.client_id),
                         ("to_plan", None, Decimal("264.00"), self.client_rec.id))
        self.assertEqual((project.start_date, project.end_date), (None, None))       # the PM plans it
        self.assertEqual(q.converted_project_id, project.id)
        fo = FinanceOrder.objects.get(sales_order=order)
        self.assertEqual((fo.status, fo.total, fo.project_id), ("to_invoice", Decimal("264.00"), project.id))
        # a second approval attempt changes nothing
        self.assertEqual(self.m.post(f"/api/v1/quotes/{qid}/approve/").status_code, 400)
        self.assertEqual((SalesOrder.objects.count(), Project.objects.count(), FinanceOrder.objects.count()), (1, 1, 1))

    def test_hand_over_is_idempotent_at_service_level(self):
        from . import services
        from .models import SalesOrder
        qid = self._approved_quote()
        q = Quote.objects.get(pk=qid)
        self.assertEqual(services.hand_over(q, self.manager).pk, SalesOrder.objects.get().pk)
        self.assertEqual(SalesOrder.objects.count(), 1)

    def test_hand_over_notifies_branch_pms_and_finance(self):
        from apps.notifications.models import Notification
        pm = make_user("pm_a", "project_manager", [self.a])
        fin = make_user("fin_a", "finance", [self.a])
        make_user("pm_b", "project_manager", [self.b])
        self._approved_quote()
        self.assertTrue(Notification.objects.filter(recipient=pm, kind="project_handover").exists())
        self.assertTrue(Notification.objects.filter(recipient=fin, kind="order_to_invoice").exists())
        self.assertEqual(Notification.objects.filter(kind="project_handover").count(), 1)

    def test_lead_only_quote_cannot_be_confirmed(self):
        from apps.crm.models import Lead
        lead = Lead.objects.create(name="L", email="l@x.com", branch=self.a)
        qid = self._create(client=None, lead=str(lead.id)).data["data"]["id"]
        self.s.post(f"/api/v1/quotes/{qid}/submit/")
        res = self.m.post(f"/api/v1/quotes/{qid}/approve/")
        self.assertEqual(res.status_code, 400)
        self.assertIn("client", res.data["errors"])

    def test_expiration_date_must_not_be_past(self):
        past = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
        res = self._create(valid_until=past)
        self.assertEqual(res.status_code, 400)
        self.assertIn("valid_until", res.data["errors"])

    def test_open_quote_past_its_date_becomes_expired(self):
        qid = self._create().data["data"]["id"]
        Quote.objects.filter(pk=qid).update(valid_until=datetime.date.today() - datetime.timedelta(days=1))
        self.assertEqual(self.s.get(f"/api/v1/quotes/{qid}/").data["status"], "expired")

    def test_customer_name_and_email_come_from_the_customer(self):
        d = self._create().data["data"]
        self.assertEqual((d["customer_name"], d["customer_email"]), ("Cli", "c@x.com"))


    def _convert_body(self):
        pm = make_user("pm1", "project_manager", [self.a])
        end = (datetime.date.today() + datetime.timedelta(days=90)).isoformat()
        return {"name": "Website build", "manager": str(pm.id),
                "start_date": datetime.date.today().isoformat(), "end_date": end}

    def test_confirmed_quote_is_already_handed_over_so_convert_is_refused(self):
        qid = self._approved_quote()
        res = self.s.post(f"/api/v1/quotes/{qid}/convert/", self._convert_body(), format="json")
        self.assertEqual(res.status_code, 400)

    def test_cannot_convert_unapproved_quote(self):
        qid = self._create().data["data"]["id"]
        res = self.s.post(f"/api/v1/quotes/{qid}/convert/", self._convert_body(), format="json")
        self.assertEqual(res.status_code, 400)


class TaxTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.admin = api_client(make_user("root", "super_admin", []))
        self.seller = api_client(make_user("seller", "sales", [self.a]))
        self.client_rec = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)

    def _tax(self, name, rate, branch, active=True):
        res = self.admin.post("/api/v1/taxes/", {"name": name, "rate": rate, "branch": str(branch.id),
                              "active": active}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        return res.data["id"]

    def test_only_super_admin_manages_taxes(self):
        self.assertEqual(self.seller.post("/api/v1/taxes/", {"name": "VAT", "rate": "5", "branch": str(self.a.id)},
                                          format="json").status_code, 403)
        tid = self._tax("VAT", "5", self.a)
        self.assertEqual(self.seller.put(f"/api/v1/taxes/{tid}/", {"name": "VAT", "rate": "9", "branch": str(self.a.id)},
                                         format="json").status_code, 403)

    def test_name_is_unique_per_branch_with_a_field_error(self):
        self._tax("VAT", "5", self.a)
        self._tax("VAT", "16", self.b)                                         # other branch: fine
        res = self.admin.post("/api/v1/taxes/", {"name": "vat", "rate": "7", "branch": str(self.a.id)}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("name", res.data["errors"])

    def test_sales_sees_only_active_taxes_of_own_branch(self):
        self._tax("VAT", "5", self.a)
        self._tax("Old", "3", self.a, active=False)
        self._tax("VAT B", "16", self.b)
        names = [t["name"] for t in self.seller.get("/api/v1/taxes/").data["results"]]
        self.assertEqual(names, ["VAT"])

    def test_quote_line_keeps_the_tax_used_and_totals_per_line(self):
        vat = self._tax("VAT", "5", self.a)
        res = self.seller.post("/api/v1/quotes/", {
            "client": str(self.client_rec.id), "branch": str(self.a.id), "valid_until": FUTURE,
            "items": [{"description": "Build", "quantity": "10", "unit": "hours", "unit_price": "100", "tax": vat},
                      {"description": "Licence", "quantity": "1", "unit": "months", "unit_price": "200"}]}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        d = res.data["data"]
        self.assertEqual((Decimal(d["subtotal"]), Decimal(d["tax"]), Decimal(d["total"])),
                         (Decimal("1200.00"), Decimal("50.00"), Decimal("1250.00")))
        self.assertEqual((d["items"][0]["tax_name"], Decimal(d["items"][0]["tax_rate"]), d["items"][0]["unit"]),
                         ("VAT", Decimal("5.00"), "hours"))
        self.admin.put(f"/api/v1/taxes/{vat}/", {"name": "VAT", "rate": "8", "branch": str(self.a.id)}, format="json")
        line = Quote.objects.get(pk=d["id"]).items.get(description="Build")
        self.assertEqual(line.tax_rate, Decimal("5.00"))                          # the rate at that time

    def test_quote_cannot_use_another_branch_or_inactive_tax(self):
        other = self._tax("VAT B", "16", self.b)
        res = self.seller.post("/api/v1/quotes/", {
            "client": str(self.client_rec.id), "branch": str(self.a.id), "valid_until": FUTURE,
            "items": [{"description": "Build", "quantity": "1", "unit_price": "100", "tax": other}]}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("tax", res.data["errors"]["items"][0])
