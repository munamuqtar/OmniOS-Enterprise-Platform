from django.core.management import call_command
from io import StringIO
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.core.testing import api_client
from apps.finance.models import BankAccount, FinanceOrder, Invoice, Payment
from apps.hr.models import Expense, Payslip


@override_settings(DEBUG=True)
class FinanceDepartmentTests(TestCase):
    """Employees of the Finance department read their branch's finance records, create invoices from orders to
    invoice and record payments (always Pending). Confirming, rejecting, reconciling, issuing and cancelling,
    timesheet invoices and bank balances stay with the Finance role."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        self.clerk_user = User.objects.get(username="finance_clerk")                 # Mogadishu, Finance department
        self.clerk = api_client(self.clerk_user)
        self.clerk_far = api_client(User.objects.get(username="clerk_nairobi"))
        self.finance = api_client(User.objects.get(username="finance"))

    def test_reads_finance_orders_invoices_and_payments_of_the_branch(self):
        for path, model, field in (("/api/v1/finance-orders/", FinanceOrder, "branch__name"),
                                   ("/api/v1/invoices/", Invoice, "branch__name"),
                                   ("/api/v1/payments/", Payment, "invoice__branch__name")):
            with self.subTest(path=path):
                res = self.clerk.get(path)
                self.assertEqual(res.status_code, 200)
                self.assertEqual(res.data["count"], model.objects.filter(**{field: "Mogadishu"}).count())
                self.assertGreater(res.data["count"], 0)
                self.assertEqual(self.clerk_far.get(path).data["count"],
                                 model.objects.filter(**{field: "Nairobi"}).count())
        self.assertEqual(self.clerk.get("/api/v1/dashboard/finance/").status_code, 200)

    def test_creates_an_invoice_from_an_order_and_records_a_pending_payment(self):
        fo = FinanceOrder.objects.filter(status="to_invoice", branch__name="Mogadishu").first()
        res = self.clerk.post(f"/api/v1/finance-orders/{fo.id}/create-invoice/", {}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        inv = Invoice.objects.filter(branch__name="Mogadishu", status__in=("issued", "partially_paid", "overdue"),
                                     balance__gt=10).first()
        bank = BankAccount.objects.get(branch__name="Mogadishu", name="My Bank")
        res = self.clerk.post("/api/v1/payments/", {"invoice": str(inv.id), "amount": "10", "method": "cash",
                              "reference": "CLERK-1", "payment_date": "2026-01-02", "bank_account": str(bank.id),
                              "initial_status": "confirmed"}, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data["data"]["status"], "pending")            # asked for confirmed: still pending

    def test_the_finance_role_keeps_confirming_reconciling_issuing_and_timesheet_invoices(self):
        inv = Invoice.objects.filter(branch__name="Mogadishu", status__in=("issued", "partially_paid", "overdue")).first()
        draft_or_any = Invoice.objects.filter(branch__name="Mogadishu").first()
        mog_payments = Payment.objects.filter(invoice__branch__name="Mogadishu")
        pay = mog_payments.filter(status="confirmed").first() or mog_payments.first()
        for method, path in (("post", "/api/v1/invoices/"), ("post", f"/api/v1/invoices/{draft_or_any.id}/issue/"),
                             ("post", f"/api/v1/invoices/{inv.id}/cancel/"),
                             ("post", f"/api/v1/payments/{pay.id}/reconcile/"), ("post", f"/api/v1/payments/{pay.id}/confirm/"),
                             ("post", f"/api/v1/payments/{pay.id}/reject/"), ("get", "/api/v1/invoices/billable/?project=x")):
            with self.subTest(path=path):
                expected = 403 if method == "post" else 400                  # billable is a read: reaches validation
                self.assertEqual(getattr(self.clerk, method)(path, {}, format="json").status_code, expected)
        res = self.clerk.post(f"/api/v1/payments/{pay.id}/reconcile/")
        self.assertEqual(res.data["message"], "Only the Finance role can confirm, reject or reconcile payments.")

    def test_no_bank_balances_but_the_selector(self):
        bank = BankAccount.objects.get(branch__name="Mogadishu", name="My Bank")
        for path in ("/api/v1/bank-accounts/", f"/api/v1/bank-accounts/{bank.id}/",
                     f"/api/v1/bank-accounts/{bank.id}/transactions/"):
            with self.subTest(path=path):
                res = self.clerk.get(path)
                self.assertEqual(res.status_code, 403)
                self.assertNotIn(b'"balance"', res.content)
        rows = self.clerk.get("/api/v1/bank-accounts/selector/", {"currency": "USD"}).data["data"]
        self.assertEqual({r["name"] for r in rows}, {"My Bank", "Salaam Bank"})
        self.assertEqual(set(rows[0]), {"id", "name"})                                # no balance, no number
        self.assertEqual({r["name"] for r in self.clerk_far.get("/api/v1/bank-accounts/selector/").data["data"]},
                         {"My Bank", "Salaam Bank"})
        far_ids = {r["id"] for r in self.clerk_far.get("/api/v1/bank-accounts/selector/").data["data"]}
        self.assertFalse(far_ids & {r["id"] for r in rows})                           # each sees only their branch

    def test_payroll_and_reimbursements_stay_with_the_finance_role(self):
        slip = Payslip.objects.filter(status="confirmed").first()
        exp = Expense.objects.filter(status="approved").first()
        self.assertEqual(self.clerk.post(f"/api/v1/payslips/{slip.id}/pay/").status_code, 403)
        self.assertEqual(self.clerk.post(f"/api/v1/expenses/{exp.id}/reimburse/").status_code, 404)    # not visible
        self.assertEqual(self.clerk.get("/api/v1/payslips/").data["count"],
                         Payslip.objects.filter(employee__user__username="finance_clerk", status__in=("confirmed", "paid")).count())
