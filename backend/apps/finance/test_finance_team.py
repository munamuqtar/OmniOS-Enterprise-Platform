from django.core.management import call_command
from io import StringIO
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.core.testing import api_client
from apps.finance.models import FinanceOrder, Invoice, Payment
from apps.hr.models import Expense, Payslip


@override_settings(DEBUG=True)
class FinanceDepartmentTests(TestCase):
    """Employees of the Finance department read their branch's finance records; only the Finance role acts."""

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def setUp(self):
        self.clerk = api_client(User.objects.get(username="finance_clerk"))          # Mogadishu, Finance department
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

    def test_cannot_create_invoices_or_record_and_reconcile_payments(self):
        fo = FinanceOrder.objects.filter(status="to_invoice", branch__name="Mogadishu").first()
        inv = Invoice.objects.filter(branch__name="Mogadishu", status__in=("issued", "partially_paid", "overdue")).first()
        draft_or_any = Invoice.objects.filter(branch__name="Mogadishu").first()
        mog_payments = Payment.objects.filter(invoice__branch__name="Mogadishu")
        pay = mog_payments.filter(status="confirmed").first() or mog_payments.first()
        for method, path in (("post", f"/api/v1/finance-orders/{fo.id}/create-invoice/"), ("post", "/api/v1/invoices/"),
                             ("post", f"/api/v1/invoices/{draft_or_any.id}/issue/"), ("post", f"/api/v1/invoices/{inv.id}/cancel/"),
                             ("post", "/api/v1/payments/"), ("post", f"/api/v1/payments/{pay.id}/reconcile/"),
                             ("post", f"/api/v1/payments/{pay.id}/confirm/"), ("get", "/api/v1/invoices/billable/?project=x")):
            with self.subTest(path=path):
                expected = 403 if method == "post" else 400                  # billable is a read: reaches validation
                self.assertEqual(getattr(self.clerk, method)(path, {}, format="json").status_code, expected)
        self.assertEqual(self.finance.post(f"/api/v1/finance-orders/{fo.id}/create-invoice/", {}, format="json").status_code, 201)

    def test_payroll_and_reimbursements_stay_with_the_finance_role(self):
        slip = Payslip.objects.filter(status="confirmed").first()
        exp = Expense.objects.filter(status="approved").first()
        self.assertEqual(self.clerk.post(f"/api/v1/payslips/{slip.id}/pay/").status_code, 403)
        self.assertEqual(self.clerk.post(f"/api/v1/expenses/{exp.id}/reimburse/").status_code, 404)    # not visible
        self.assertEqual(self.clerk.get("/api/v1/payslips/").data["count"],
                         Payslip.objects.filter(employee__user__username="finance_clerk", status__in=("confirmed", "paid")).count())
