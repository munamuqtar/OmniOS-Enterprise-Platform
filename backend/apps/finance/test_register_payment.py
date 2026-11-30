"""Register payment: recorded and confirmed at once, Unpaid -> Partial -> Paid, never overpaid, idempotent,
Finance roles only, branch isolation, and both invoice sources."""
import datetime
import uuid
from decimal import Decimal
from django.test import TestCase
from apps.audit.models import AuditLog
from apps.notifications.models import Notification
from apps.core.testing import api_client, make_user
from .models import Invoice, Payment
from .test_banks import BankBase, data

TODAY = datetime.date.today()


class RegisterPaymentTests(BankBase):
    def register(self, client=None, inv=None, **over):
        body = {"amount": "500.00", "method": "cash", "bank_account": str(self.my_bank.id), **over}
        body = {k: v for k, v in body.items() if v is not None}
        return (client or self.fin).post(f"/api/v1/invoices/{(inv or self.inv).id}/register-payment/", body, format="json")

    def status(self):
        d = data(self.fin.get(f"/api/v1/invoices/{self.inv.id}/"))
        return d["payment_status"], Decimal(d["amount_paid"]), Decimal(d["balance"]), d["status"]

    def test_a_full_payment_makes_it_paid_at_once(self):
        res = data(self.register(), 201)
        self.assertEqual(res["message"], "Paid in full")
        self.assertEqual((res["invoice"]["payment_status"], res["payment"]["status"]), ("paid", "confirmed"))
        self.assertEqual(self.status(), ("paid", Decimal("500"), Decimal("0"), "paid"))
        p = Payment.objects.get()
        self.assertEqual((p.reference, p.payment_date, p.recorded_by, p.bank_account), ("", TODAY, self.fin_user, self.my_bank))
        self.assertTrue(AuditLog.objects.filter(record_type="payment", action="create").exists())
        self.assertEqual(self.balance(self.my_bank), Decimal("1500"))                             # opening 1000 + 500

    def test_partial_then_the_rest(self):
        res = data(self.register(amount="300", reference="BT-1", notes="first half"), 201)
        self.assertEqual(res["message"], "Partial: 200.00 USD remaining")
        self.assertEqual(self.status(), ("partial", Decimal("300"), Decimal("200"), "partially_paid"))
        res = data(self.register(amount="200"), 201)
        self.assertEqual((res["message"], self.status()[0]), ("Paid in full", "paid"))

    def test_overpay_zero_and_future_dates_are_field_errors(self):
        self.assertIn("Overpayments are not allowed", self.register(amount="500.01").data["errors"]["amount"][0])
        self.assertEqual(self.register(amount="0").data["errors"]["amount"], ["Amount must be greater than zero."])
        self.assertIn("payment_date", self.register(payment_date=(TODAY + datetime.timedelta(days=1)).isoformat()).data["errors"])
        self.assertIn("method", self.register(method="gold").data["errors"])
        self.assertIn("bank_account", self.register(bank_account=None).data["errors"])
        self.assertIn("KES", self.register(bank_account=str(self.kes.id)).data["errors"]["bank_account"][0])
        self.assertFalse(Payment.objects.exists())

    def test_a_double_submit_creates_one_payment(self):
        key = uuid.uuid4().hex
        data(self.register(amount="300", idempotency_key=key), 201)
        res = self.register(amount="300", idempotency_key=key)                        # the same dialog, sent twice
        self.assertEqual((res.status_code, res.data["errors"]["payment"]),
                         (400, ["This payment was already registered (the request was sent twice)."]))
        self.assertEqual(Payment.objects.count(), 1)
        data(self.register(amount="200"), 201)                                         # paid now
        res = self.register(amount="200", idempotency_key=uuid.uuid4().hex)            # a second "Pay in full"
        self.assertEqual(res.data["errors"]["amount"], ["This invoice is already paid."])
        self.assertEqual((Payment.objects.count(), self.status()[:3]), (2, ("paid", Decimal("500"), Decimal("0"))))

    def test_pending_or_rejected_payments_never_count(self):
        pending = data(self.pay(amount="200", initial_status="pending"), 201)
        self.assertEqual(self.status()[0], "unpaid")
        self.assertIn("waiting for confirmation", self.register(amount="400").data["errors"]["amount"][0])   # 300 room
        done = data(self.register(amount="100"), 201)
        data(self.fin.post(f"/api/v1/payments/{done['payment']['id']}/reject/", {"reason": "Bounced"}, format="json"))
        self.assertEqual(self.status()[:3], ("unpaid", Decimal("0"), Decimal("500")))
        data(self.fin.post(f"/api/v1/payments/{pending['id']}/confirm/"))
        self.assertEqual(self.status()[0], "partial")

    def test_who_may_register(self):
        clerk = data(self.register(client=self.clerk, amount="50"), 201)           # Finance employees record payments
        self.assertEqual(clerk["payment"]["status"], "confirmed")
        self.assertTrue(Notification.objects.filter(recipient=self.fin_user, kind="payment_recorded").exists())   # as today
        admin = api_client(make_user("root2", "super_admin", []))
        self.assertEqual(self.register(client=admin, amount="50").status_code, 201)
        for role in ("sales_manager", "project_manager", "hr", "employee", "sales"):
            c = api_client(make_user(f"u_{role}", role, [self.a]))
            with self.subTest(role=role):
                self.assertEqual(self.register(client=c, amount="1").status_code, 403)
        self.assertEqual(self.register(client=self.fin_b, amount="1").status_code, 404)        # another branch
        self.assertEqual(Payment.objects.count(), 2)

    def test_reconcile_and_reject_stay_with_the_finance_role(self):
        p = data(self.register(client=self.clerk, amount="50"), 201)["payment"]
        for verb in ("reconcile", "reject"):
            self.assertEqual(self.clerk.post(f"/api/v1/payments/{p['id']}/{verb}/", {"reason": "x"}, format="json").status_code, 403)
        self.assertEqual(data(self.fin.post(f"/api/v1/payments/{p['id']}/reconcile/"))["status"], "reconciled")

    def test_draft_invoices_take_no_payment(self):
        Invoice.objects.filter(pk=self.inv.pk).update(status="draft")
        self.assertIn("invoice", self.register().data["errors"])


class BothSourcesTests(TestCase):
    """Timesheet invoices and order invoices are paid the same way (on the seeded demo)."""
    @classmethod
    def setUpTestData(cls):
        from io import StringIO
        from django.core.management import call_command
        from django.test.utils import override_settings
        with override_settings(DEBUG=True):
            call_command("seed_demo", stdout=StringIO())

    def test_both_sources_unpaid_to_paid(self):
        from django.db.models import Sum
        from apps.accounts.models import User
        from .models import BankAccount
        admin = api_client(User.objects.get(username="admin"))
        for source in ("timesheets", "order"):
            with self.subTest(source=source):
                inv = Invoice.objects.filter(invoice_source=source, status__in=("issued", "overdue"), amount_paid=0).first()
                self.assertIsNotNone(inv, f"the seed has an unpaid {source} invoice")
                self.assertFalse(inv.payments.filter(status="pending").exists())
                bank = BankAccount.objects.filter(branch=inv.branch, currency=inv.currency).first()
                res = data(admin.post(f"/api/v1/invoices/{inv.id}/register-payment/", {
                    "amount": str(inv.balance), "method": "bank_transfer", "bank_account": str(bank.id)}, format="json"), 201)
                self.assertEqual((res["message"], res["invoice"]["payment_status"], res["invoice"]["status"]),
                                 ("Paid in full", "paid", "paid"))
                self.assertEqual(inv.payments.aggregate(t=Sum("amount"))["t"], inv.total)
