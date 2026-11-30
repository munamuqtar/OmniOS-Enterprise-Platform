import datetime
from decimal import Decimal
from django.test import TestCase
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import make_user, api_client
from apps.finance.models import BankAccount, Invoice
from apps.hr.models import Employee
from apps.notifications.models import Notification
from apps.organizations.models import Organization

TODAY = datetime.date.today()
TODAY_ISO = TODAY.isoformat()
FUTURE = (TODAY + datetime.timedelta(days=30)).isoformat()
QUAL = {"business_requirement": "ERP system", "budget": "10000", "customer_interest": "high",
        "expected_timeline": "3 months"}

def plain(res, code=200):          # standard DRF responses: the object itself
    assert res.status_code == code, (res.status_code, res.data)
    return res.data

def wrapped(res, code=200):        # action responses: {"success", "message", "data", "errors"}
    assert res.status_code == code, (res.status_code, res.data)
    return res.data["data"]

def kinds(user):
    return set(Notification.objects.filter(recipient=user).values_list("kind", flat=True))


def bank_for(invoice_id):
    """A bank account in the invoice's branch and currency (payments must name one)."""
    inv = Invoice.objects.get(pk=invoice_id)
    return str(BankAccount.objects.get_or_create(branch=inv.branch, name="My Bank", defaults={"currency": inv.currency})[0].id)

class WorkflowTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("seller", "sales", [self.a])
        self.manager = make_user("mgr", "sales_manager", [self.a])
        self.a.manager = self.manager
        self.a.save()
        self.pm = make_user("pm", "project_manager", [self.a])
        self.emp_user = make_user("emp", "employee", [self.a])
        self.fin = make_user("fin", "finance", [self.a])
        self.admin = make_user("root", "super_admin", [])
        self.emp = Employee.objects.create(work_department="project", employee_number="E1", first_name="Eva", last_name="One",
                                           email="eva@x.com", branch=self.a, hire_date=TODAY, user=self.emp_user)
        self.s, self.m, self.p = api_client(self.seller), api_client(self.manager), api_client(self.pm)
        self.e, self.f, self.root = api_client(self.emp_user), api_client(self.fin), api_client(self.admin)

    def test_lead_to_payment_end_to_end(self):
        s, m, p, e, f, root = self.s, self.m, self.p, self.e, self.f, self.root

        # 1-2. Lead captured and qualified
        lead = plain(s.post("/api/v1/leads/", {"name": "Sahan", "company_name": "Sahan Foods",
                     "email": "sahan@foods.test", "branch": str(self.a.id)}, format="json"), 201)
        lid = lead["id"]
        self.assertEqual(lead["status"], "new")
        self.assertEqual(wrapped(s.post(f"/api/v1/leads/{lid}/qualify/", QUAL, format="json"))["status"], "qualified")

        # 3. The lead becomes a customer, then the quotation is approved (a seller cannot approve their own)
        converted = wrapped(s.post(f"/api/v1/leads/{lid}/convert/", {"address": "Mogadishu"}, format="json"), 201)
        cid = converted["client"]["id"]
        self.assertEqual(converted["lead"]["status"], "converted")
        quote = wrapped(s.post("/api/v1/quotes/", {"lead": lid, "branch": str(self.a.id), "valid_until": FUTURE,
                        "tax_rate": "10", "items": [{"description": "ERP rollout", "quantity": "100",
                        "unit_price": "50"}]}, format="json"), 201)
        qid = quote["id"]
        self.assertEqual(Decimal(quote["total"]), Decimal("5500.00"))
        self.assertEqual(wrapped(s.post(f"/api/v1/quotes/{qid}/submit/"))["status"], "pending_approval")
        self.assertEqual(s.post(f"/api/v1/quotes/{qid}/approve/").status_code, 403)
        self.assertEqual(wrapped(m.post(f"/api/v1/quotes/{qid}/approve/"))["status"], "approved")

        # 4. Opportunity walked to Approved
        opp = plain(s.post("/api/v1/opportunities/", {"name": "ERP deal", "client": cid, "branch": str(self.a.id),
                    "contact_name": "Sahan", "contact_email": "sahan@foods.test", "contact_phone": "+252 61 000",
                    "expected_revenue": "5500"}, format="json"), 201)
        for stage in ("qualified", "proposition", "approved"):
            wrapped(s.post(f"/api/v1/opportunities/{opp['id']}/stage/", {"stage": stage}, format="json"))

        # 5. Confirmation handed the quote over as a project; the PM takes it over, staffs it, creates a task
        handovers = wrapped(p.get("/api/v1/projects/handovers/?unassigned=1"))
        self.assertEqual(len(handovers), 1)
        pid = handovers[0]["id"]
        project = wrapped(p.post(f"/api/v1/projects/{pid}/take-over/"))
        self.assertEqual((project["status"], project["needs_planning"], Decimal(project["budget"])), ("to_plan", True, Decimal("5500.00")))
        self.assertEqual(p.post(f"/api/v1/projects/{pid}/status/", {"status": "active"}, format="json").status_code, 400)
        project = wrapped(p.post(f"/api/v1/projects/{pid}/plan/", {"start_date": TODAY_ISO, "end_date": FUTURE}, format="json"))
        self.assertEqual((project["status"], project["needs_planning"]), ("planned", False))
        self.assertEqual(str(project["client"]), str(cid))
        wrapped(p.post(f"/api/v1/projects/{pid}/members/", {"employee": str(self.emp.id), "role": "Dev"},
                       format="json"), 201)
        wrapped(p.post(f"/api/v1/projects/{pid}/status/", {"status": "active"}, format="json"))
        task = plain(p.post("/api/v1/tasks/", {"project": pid, "title": "Build", "start_date": TODAY_ISO, "due_date": FUTURE, "estimated_hours": "16",
                     "assigned_employee": str(self.emp.id)}, format="json"), 201)
        tid = task["id"]
        for status in ("in_progress", "review"):
            wrapped(e.post(f"/api/v1/tasks/{tid}/status/", {"status": status}, format="json"))
        self.assertEqual(e.post(f"/api/v1/tasks/{tid}/status/", {"status": "completed"}, format="json").status_code, 403)
        self.assertEqual(wrapped(p.post(f"/api/v1/tasks/{tid}/status/", {"status": "completed"}, format="json"))["status"], "completed")
        # 6. Timesheet submitted by the employee and approved by the project manager
        ts = plain(e.post("/api/v1/timesheets/", {"project": pid, "task": tid, "work_date": TODAY_ISO,
                   "hours": "8", "description": "Built it"}, format="json"), 201)
        wrapped(e.post(f"/api/v1/timesheets/{ts['id']}/submit/"))
        self.assertEqual(wrapped(p.post(f"/api/v1/timesheets/{ts['id']}/approve/"))["status"], "approved")

        # 7. Finance invoices the approved work (and cannot bill it twice)
        billable = wrapped(f.get(f"/api/v1/invoices/billable/?project={pid}"))
        self.assertEqual((billable["count"], Decimal(str(billable["total_hours"]))), (1, Decimal("8")))
        invoice = wrapped(f.post("/api/v1/invoices/", {"project": pid, "due_date": FUTURE, "tax_rate": "10",
                          "hourly_rate": "100.00", "timesheet_ids": [ts["id"]]}, format="json"), 201)
        iid = invoice["id"]
        self.assertEqual(Decimal(invoice["total"]), Decimal("880.00"))
        self.assertEqual(wrapped(f.get(f"/api/v1/invoices/billable/?project={pid}"))["count"], 0)
        self.assertEqual(wrapped(f.post(f"/api/v1/invoices/{iid}/issue/"))["status"], "issued")

        # 8. Payments recorded and reconciled
        bank = bank_for(iid)
        self.assertEqual(plain(f.get(f"/api/v1/invoices/{iid}/"))["payment_status"], "unpaid")
        pay1 = wrapped(f.post("/api/v1/payments/", {"invoice": iid, "amount": "400", "method": "bank_transfer", "bank_account": bank,
                        "reference": "BT-1", "payment_date": TODAY_ISO}, format="json"), 201)
        self.assertEqual(plain(f.get(f"/api/v1/invoices/{iid}/"))["status"], "partially_paid")
        pay2 = wrapped(f.post("/api/v1/payments/", {"invoice": iid, "amount": "480", "method": "bank_transfer", "bank_account": bank,
                        "reference": "BT-2", "payment_date": TODAY_ISO}, format="json"), 201)
        for pay in (pay1, pay2):
            wrapped(f.post(f"/api/v1/payments/{pay['id']}/reconcile/"))
        final = plain(f.get(f"/api/v1/invoices/{iid}/"))
        self.assertEqual((final["status"], Decimal(final["balance"])), ("paid", Decimal("0.00")))
        history = [h["to_status"] for h in wrapped(f.get(f"/api/v1/invoices/{iid}/history/"))]
        self.assertEqual(history, ["draft", "issued", "partially_paid", "paid"])

        # Dashboards reflect everything that just happened
        ex = wrapped(root.get("/api/v1/dashboard/executive/"))["kpis"]
        self.assertEqual((ex["total_clients"], ex["total_leads"], ex["active_projects"], ex["total_invoices"]), (1, 1, 1, 1))
        self.assertEqual(wrapped(f.get("/api/v1/dashboard/finance/"))["kpis"]["paid_invoices"], 1)
        self.assertEqual(wrapped(f.get("/api/v1/dashboard/finance/"))["reconciliation_status"]["reconciled"], 2)
        self.assertEqual(wrapped(s.get("/api/v1/dashboard/sales/"))["kpis"]["approved_opportunities"], 1)
        pk = wrapped(p.get("/api/v1/dashboard/projects/"))["kpis"]
        self.assertEqual((pk["approved_timesheets"], Decimal(str(pk["approved_hours"]))), (1, Decimal("8")))

        # Notifications reached the right people
        self.assertIn("quote_submitted", kinds(self.manager))
        self.assertIn("quote_approved", kinds(self.seller))
        self.assertTrue({"project_handover", "timesheet_submitted"} <= kinds(self.pm))
        self.assertTrue({"project_assigned", "task_assigned", "timesheet_approved"} <= kinds(self.emp_user))

        # Audit trail captured the money movements
        self.assertGreaterEqual(AuditLog.objects.filter(record_type="invoice", action="status_change").count(), 3)
        self.assertEqual(AuditLog.objects.filter(record_type="payment", action="create").count(), 2)

        # Branch isolation: another branch sees none of it
        sales_b = api_client(make_user("sales_b", "sales", [self.b]))
        fin_b = api_client(make_user("fin_b", "finance", [self.b]))
        self.assertEqual(sales_b.get(f"/api/v1/leads/{lid}/").status_code, 404)
        self.assertEqual(fin_b.get(f"/api/v1/invoices/{iid}/").status_code, 404)
        self.assertEqual(wrapped(fin_b.get("/api/v1/dashboard/finance/"))["kpis"]["total_invoices"], 0)

    def test_opportunity_to_order_invoice_and_payment(self):
        """Phase A: kanban -> customer -> quotation with taxes -> confirmation hand-over -> invoice -> payment."""
        from apps.crm.models import Client
        from apps.finance.models import FinanceOrder
        from apps.projects.models import Project
        from apps.sales.models import SalesOrder
        s, m, p, f, root = self.s, self.m, self.p, self.f, self.root

        # Super Admin sets up a tax for the branch
        vat = plain(root.post("/api/v1/taxes/", {"name": "VAT", "rate": "5", "branch": str(self.a.id)}, format="json"), 201)

        # 1. Sales creates an opportunity and drags it across the board
        opp = plain(s.post("/api/v1/opportunities/", {"name": "Fleet tracking", "contact_name": "Ayaan Warsame",
                    "contact_email": "ayaan@fleet.test", "contact_phone": "+252 61 444 0000",
                    "expected_revenue": "3000"}, format="json"), 201)
        for stage in ("qualified", "proposition", "approved"):
            moved = wrapped(s.post(f"/api/v1/opportunities/{opp['id']}/stage/", {"stage": stage}, format="json"))
        cid = moved["client"]
        customers = plain(s.get("/api/v1/clients/"))["results"]
        self.assertEqual([c["email"] for c in customers], ["ayaan@fleet.test"])

        # 2. Quotation with two lines and a tax, submitted and confirmed by the branch manager
        quote = wrapped(s.post("/api/v1/quotes/", {"client": cid, "opportunity": opp["id"], "branch": str(self.a.id),
                        "valid_until": FUTURE, "items": [
                            {"description": "Tracker setup", "quantity": "10", "unit": "hours", "unit_price": "100", "tax": vat["id"]},
                            {"description": "Platform", "quantity": "2", "unit": "months", "unit_price": "250"}]},
                        format="json"), 201)
        self.assertEqual((Decimal(quote["subtotal"]), Decimal(quote["tax"]), Decimal(quote["total"])),
                         (Decimal("1500.00"), Decimal("50.00"), Decimal("1550.00")))
        self.assertEqual(quote["customer_email"], "ayaan@fleet.test")
        wrapped(s.post(f"/api/v1/quotes/{quote['id']}/submit/"))
        self.assertEqual(s.post(f"/api/v1/opportunities/{opp['id']}/stage/", {"stage": "proposition"},
                                format="json").status_code, 400)          # quoted: must stay Approved
        self.assertEqual(wrapped(m.post(f"/api/v1/quotes/{quote['id']}/approve/"))["status"], "approved")

        # order, project and finance record exist exactly once
        self.assertEqual((SalesOrder.objects.count(), Project.objects.count(), FinanceOrder.objects.count()), (1, 1, 1))
        order = plain(s.get("/api/v1/sales-orders/"))["results"][0]
        self.assertEqual((str(order["quote"]), Decimal(order["total"]), len(order["lines"])), (quote["id"], Decimal("1550.00"), 2))
        self.assertEqual(s.post("/api/v1/sales-orders/", {}, format="json").status_code, 405)    # read only
        self.assertEqual(len(wrapped(p.get("/api/v1/projects/handovers/"))), 1)
        fo = plain(f.get("/api/v1/finance-orders/?status=to_invoice"))["results"]
        self.assertEqual(len(fo), 1)
        self.assertEqual(s.post(f"/api/v1/finance-orders/{fo[0]['id']}/create-invoice/").status_code, 403)

        # 3. Finance creates the invoice from the order, issues it, records and reconciles the payment
        inv = wrapped(f.post(f"/api/v1/finance-orders/{fo[0]['id']}/create-invoice/", {"due_date": FUTURE},
                             format="json"), 201)
        self.assertEqual((inv["invoice_source"], Decimal(inv["total"]), len(inv["items"])), ("order", Decimal("1550.00"), 2))
        self.assertEqual(plain(f.get(f"/api/v1/finance-orders/{fo[0]['id']}/"))["status"], "invoiced")
        self.assertEqual(plain(s.get(f"/api/v1/sales-orders/{order['id']}/"))["status"], "invoiced")
        self.assertEqual(f.post(f"/api/v1/finance-orders/{fo[0]['id']}/create-invoice/").status_code, 400)  # only once
        wrapped(f.post(f"/api/v1/invoices/{inv['id']}/issue/"))
        pay = wrapped(f.post("/api/v1/payments/", {"invoice": inv["id"], "amount": "1550", "method": "bank_transfer",
                      "bank_account": bank_for(inv["id"]),
                      "reference": "BT-77", "payment_date": TODAY_ISO}, format="json"), 201)
        self.assertEqual(plain(f.get(f"/api/v1/invoices/{inv['id']}/"))["payment_status"], "paid")
        wrapped(f.post(f"/api/v1/payments/{pay['id']}/reconcile/"))
        final = plain(f.get(f"/api/v1/invoices/{inv['id']}/"))
        self.assertEqual((final["status"], final["payment_status"], Decimal(final["balance"])), ("paid", "paid", Decimal("0.00")))

        # dashboards, notifications, audit
        k = wrapped(f.get("/api/v1/dashboard/finance/"))["kpis"]
        self.assertEqual(k["orders_to_invoice"], 0)
        self.assertEqual(wrapped(s.get("/api/v1/dashboard/sales/"))["kpis"]["confirmed_orders"], 1)
        self.assertIn("project_handover", kinds(self.pm))
        self.assertIn("order_to_invoice", kinds(self.fin))
        self.assertTrue(AuditLog.objects.filter(record_type="salesorder", action="create").exists())
        self.assertTrue(AuditLog.objects.filter(record_type="financeorder", action="status_change").exists())

        # branch isolation
        sales_b = api_client(make_user("sales_b", "sales", [self.b]))
        self.assertEqual(sales_b.get(f"/api/v1/clients/{cid}/").status_code, 404)
        self.assertEqual(sales_b.get(f"/api/v1/opportunities/{opp['id']}/").status_code, 404)
        self.assertEqual(plain(sales_b.get("/api/v1/taxes/"))["count"], 0)
        self.assertEqual(plain(sales_b.get("/api/v1/sales-orders/"))["count"], 0)
        self.assertEqual(Client.objects.count(), 1)
