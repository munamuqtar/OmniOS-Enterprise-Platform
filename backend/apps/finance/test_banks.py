"""Bank accounts: only a Super Admin manages them, the Finance role reads balances of its branches, balances are
computed from confirmed payments, and every payment names a bank of the invoice's branch and currency."""
import datetime
import uuid
from decimal import Decimal
from django.test import TestCase
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.organizations.models import Organization
from apps.projects.models import Project
from .models import BankAccount, Invoice, Payment

TODAY = datetime.date.today()


def data(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    d = res.data
    return d["data"] if isinstance(d, dict) and "success" in d else d


class BankBase(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="Mogadishu", branch_code="MOG")
        self.b = Branch.objects.create(organization=org, name="Nairobi", branch_code="NBO")
        self.admin_user = make_user("root", "super_admin", [])
        self.admin = api_client(self.admin_user)
        self.fin_user = make_user("fin", "finance", [self.a])
        self.fin = api_client(self.fin_user)
        self.fin_b = api_client(make_user("fin_b", "finance", [self.b]))
        self.clerk = api_client(make_user("clerk", "finance_employee", [self.a]))
        self.my_bank = BankAccount.objects.create(name="My Bank", currency="USD", branch=self.a, opening_balance=Decimal("1000"))
        self.salaam = BankAccount.objects.create(name="Salaam Bank", currency="USD", branch=self.a)
        self.kes = BankAccount.objects.create(name="KES Bank", currency="KES", branch=self.a)
        self.far = BankAccount.objects.create(name="My Bank", currency="USD", branch=self.b, opening_balance=Decimal("50"))
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        project = Project.objects.create(project_code="P1", name="P", client=client, branch=self.a,
                                         start_date=TODAY, end_date=TODAY, status="active")
        self.inv = Invoice.objects.create(invoice_number="INV-1", client=client, branch=self.a, project=project,
                                          due_date=TODAY + datetime.timedelta(days=30), total=Decimal("500"),
                                          balance=Decimal("500"), status="issued", currency="USD")

    def pay(self, client=None, amount="100", bank=None, **over):
        body = {"invoice": str(self.inv.id), "amount": amount, "method": "bank_transfer", "reference": uuid.uuid4().hex[:8],
                "payment_date": TODAY.isoformat(), "bank_account": str((bank or self.my_bank).id), **over}
        if body["bank_account"] is None:
            body.pop("bank_account")
        return (client or self.fin).post("/api/v1/payments/", body, format="json")

    def balance(self, bank, client=None):
        return Decimal(str(data((client or self.fin).get(f"/api/v1/bank-accounts/{bank.id}/"))["balance"]))


class BankAccountAccessTests(BankBase):
    def body(self, **over):
        return {"name": "Dahabshiil", "account_number": "DB-1", "currency": "usd", "branch": str(self.a.id),
                "opening_balance": "250.00", "active": True, **over}

    def test_only_a_super_admin_creates_edits_or_deactivates(self):
        created = data(self.admin.post("/api/v1/bank-accounts/", self.body(), format="json"), 201)
        self.assertEqual((created["currency"], Decimal(created["balance"])), ("USD", Decimal("250.00")))
        self.assertTrue(AuditLog.objects.filter(record_type="bankaccount", action="create").exists())
        others = {"finance": self.fin, "finance_employee": self.clerk}
        for role in ("hr", "sales_manager", "project_manager", "employee", "sales"):
            others[role] = api_client(make_user(f"u_{role}", role, [self.a]))
        for role, client in others.items():
            with self.subTest(role=role):
                res = client.post("/api/v1/bank-accounts/", self.body(name=f"X {role}"), format="json")
                self.assertEqual(res.status_code, 403)
                self.assertEqual(client.put(f"/api/v1/bank-accounts/{created['id']}/", self.body(), format="json").status_code, 403)
                self.assertEqual(client.patch(f"/api/v1/bank-accounts/{created['id']}/", {"active": False}, format="json").status_code, 403)
        res = self.fin.post("/api/v1/bank-accounts/", self.body(name="Mine"), format="json")
        self.assertEqual(res.data["message"], "Only a Super Admin can create or change bank accounts.")
        off = data(self.admin.patch(f"/api/v1/bank-accounts/{created['id']}/", {"active": False}, format="json"))
        self.assertFalse(off["active"])
        self.assertEqual(self.admin.delete(f"/api/v1/bank-accounts/{created['id']}/").status_code, 405)   # deactivate instead

    def test_names_are_unique_per_branch_and_fields_are_validated(self):
        res = self.admin.post("/api/v1/bank-accounts/", self.body(name="my bank"), format="json")
        self.assertIn("name", res.data["errors"])
        self.assertEqual(self.admin.post("/api/v1/bank-accounts/", self.body(name="Salaam Bank", branch=str(self.b.id)),
                                         format="json").status_code, 201)                  # same name, other branch
        res = self.admin.post("/api/v1/bank-accounts/", self.body(name="Z", currency="dollars", opening_balance="-1"), format="json")
        self.assertEqual(set(res.data["errors"]), {"currency", "opening_balance"})

    def test_branch_and_currency_are_fixed_once_money_came_in(self):
        self.pay()
        res = self.admin.patch(f"/api/v1/bank-accounts/{self.my_bank.id}/", {"currency": "EUR"}, format="json")
        self.assertIn("currency", res.data["errors"])
        self.assertEqual(self.admin.patch(f"/api/v1/bank-accounts/{self.my_bank.id}/", {"name": "My Bank Ltd"},
                                          format="json").status_code, 200)

    def test_finance_sees_balances_of_its_branches_only(self):
        rows = data(self.fin.get("/api/v1/bank-accounts/"))["results"]
        self.assertEqual({r["name"] for r in rows}, {"My Bank", "Salaam Bank", "KES Bank"})
        self.assertTrue(all("balance" in r for r in rows))
        self.assertEqual(self.fin.get(f"/api/v1/bank-accounts/{self.far.id}/").status_code, 404)
        self.assertEqual(self.fin_b.get(f"/api/v1/bank-accounts/{self.my_bank.id}/").status_code, 404)
        self.assertEqual(len(data(self.admin.get("/api/v1/bank-accounts/"))["results"]), 4)

    def test_finance_employees_and_other_roles_get_403_on_balances(self):
        for role in ("finance_employee", "hr", "sales_manager", "project_manager", "employee"):
            c = self.clerk if role == "finance_employee" else api_client(make_user(f"r_{role}", role, [self.a]))
            with self.subTest(role=role):
                self.assertEqual(c.get("/api/v1/bank-accounts/").status_code, 403)
                self.assertEqual(c.get(f"/api/v1/bank-accounts/{self.my_bank.id}/").status_code, 403)
                self.assertEqual(c.get(f"/api/v1/bank-accounts/{self.my_bank.id}/transactions/").status_code, 403)
        res = self.clerk.get("/api/v1/bank-accounts/")
        self.assertEqual(res.data["message"], "Bank accounts and balances are only for the Finance manager and the Super Admin.")

    def test_selector_gives_id_and_name_of_active_accounts_in_branch_and_currency(self):
        BankAccount.objects.create(name="Closed", currency="USD", branch=self.a, active=False)
        rows = data(self.clerk.get("/api/v1/bank-accounts/selector/", {"branch": str(self.a.id), "currency": "USD"}))
        self.assertEqual([r["name"] for r in rows], ["My Bank", "Salaam Bank"])
        self.assertEqual(set(rows[0]), {"id", "name"})
        self.assertEqual(data(self.clerk.get("/api/v1/bank-accounts/selector/", {"branch": str(self.b.id)})), [])
        self.assertEqual(api_client(make_user("hr1", "hr", [self.a])).get("/api/v1/bank-accounts/selector/").status_code, 403)


class PaymentBankTests(BankBase):
    def test_payment_without_a_bank_is_rejected(self):
        res = self.pay(bank_account=None)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(res.data["errors"]["bank_account"], ["Choose the bank account that received the money."])

    def test_currency_branch_and_inactive_banks_are_rejected(self):
        res = self.pay(bank=self.kes)
        self.assertIn("KES", res.data["errors"]["bank_account"][0])
        res = self.pay(bank=self.far)                                  # another branch
        self.assertIn("bank_account", res.data["errors"])
        res = self.pay(client=self.admin, bank=self.far)               # even for a Super Admin
        self.assertEqual(res.data["errors"]["bank_account"], ["The bank account must belong to the invoice's branch."])
        BankAccount.objects.filter(pk=self.salaam.pk).update(active=False)
        self.assertEqual(self.pay(bank=self.salaam).data["errors"]["bank_account"], ["This bank account is inactive."])
        self.assertFalse(Payment.objects.exists())

    def test_overpayment_is_rejected_with_a_field_error(self):
        res = self.pay(amount="500.01")
        self.assertIn("Overpayments are not allowed", res.data["errors"]["amount"][0])

    def test_balance_rises_on_confirm_never_on_pending_or_rejected(self):
        self.assertEqual(self.balance(self.my_bank), Decimal("1000"))
        pending = data(self.pay(amount="200", initial_status="pending"), 201)
        self.assertEqual(self.balance(self.my_bank), Decimal("1000"))                     # pending: no change
        data(self.fin.post(f"/api/v1/payments/{pending['id']}/confirm/"))
        self.assertEqual(self.balance(self.my_bank), Decimal("1200"))                     # confirmed
        data(self.fin.post(f"/api/v1/payments/{pending['id']}/reconcile/"))
        self.assertEqual(self.balance(self.my_bank), Decimal("1200"))                     # reconciled still counts
        other = data(self.pay(amount="50"), 201)                                          # recorded as confirmed
        self.assertEqual(self.balance(self.my_bank), Decimal("1250"))
        data(self.fin.post(f"/api/v1/payments/{other['id']}/reject/", {"reason": "Bounced"}, format="json"))
        self.assertEqual(self.balance(self.my_bank), Decimal("1200"))                     # rejected never counts
        never = data(self.pay(amount="10", initial_status="pending"), 201)
        data(self.fin.post(f"/api/v1/payments/{never['id']}/reject/", {"reason": "Wrong"}, format="json"))
        self.assertEqual(self.balance(self.my_bank), Decimal("1200"))
        self.assertEqual(self.balance(self.salaam), Decimal("0"))                         # other accounts untouched

    def test_transactions_and_list_totals(self):
        data(self.pay(amount="120"), 201)
        data(self.pay(amount="30", bank=self.salaam), 201)
        tx = data(self.fin.get(f"/api/v1/bank-accounts/{self.my_bank.id}/transactions/"))
        self.assertEqual([(p["amount"], p["status"], p["invoice_number"]) for p in tx["payments"]], [("120.00", "confirmed", "INV-1")])
        listing = data(self.fin.get("/api/v1/bank-accounts/", {"currency": "USD"}))
        self.assertEqual(listing["totals"]["balance"], [{"currency": "USD", "amount": Decimal("1150.00")}])
        one = data(self.fin.get("/api/v1/bank-accounts/", {"id": str(self.salaam.id)}))
        self.assertEqual((one["count"], one["totals"]["balance"][0]["amount"]), (1, Decimal("30.00")))

    def test_payments_show_their_bank(self):
        p = data(self.pay(), 201)
        self.assertEqual((p["bank_account"], p["bank_account_name"]), (self.my_bank.id, "My Bank"))
        rows = data(self.fin.get(f"/api/v1/invoices/{self.inv.id}/payments/"))
        self.assertEqual(rows[0]["bank_account_name"], "My Bank")


class InvoicePaymentStatusTests(BankBase):
    def status(self, client=None):
        d = data((client or self.fin).get(f"/api/v1/invoices/{self.inv.id}/"))
        return d["payment_status"], Decimal(d["amount_paid"]), Decimal(d["balance"]), d["status"]

    def test_unpaid_then_partial_then_paid(self):
        self.assertEqual(self.status(), ("unpaid", Decimal("0"), Decimal("500"), "issued"))
        pending = data(self.pay(amount="300", initial_status="pending"), 201)
        self.assertEqual(self.status()[0], "unpaid")                                      # pending does not count
        data(self.fin.post(f"/api/v1/payments/{pending['id']}/confirm/"))
        self.assertEqual(self.status(), ("partial", Decimal("300"), Decimal("200"), "partially_paid"))
        last = data(self.pay(amount="200"), 201)
        self.assertEqual(self.status(), ("paid", Decimal("500"), Decimal("0"), "paid"))
        data(self.fin.post(f"/api/v1/payments/{last['id']}/reject/", {"reason": "Bounced"}, format="json"))
        self.assertEqual(self.status(), ("partial", Decimal("300"), Decimal("200"), "partially_paid"))   # back again

    def test_filter_by_payment_status_and_totals(self):
        Invoice.objects.create(invoice_number="INV-2", client=self.inv.client, branch=self.a, project=self.inv.project,
                                         due_date=self.inv.due_date, total=Decimal("100"), amount_paid=Decimal("40"),
                                         balance=Decimal("60"), status="partially_paid", currency="USD")
        Invoice.objects.create(invoice_number="INV-3", client=self.inv.client, branch=self.a, project=self.inv.project,
                               due_date=self.inv.due_date, total=Decimal("80"), amount_paid=Decimal("80"),
                               balance=Decimal("0"), status="paid", currency="USD")
        Invoice.objects.create(invoice_number="INV-9", client=self.inv.client, branch=self.b, project=self.inv.project,
                               due_date=self.inv.due_date, total=Decimal("80"), balance=Decimal("80"), status="issued", currency="USD")

        def names(**params):
            return [r["invoice_number"] for r in data(self.fin.get("/api/v1/invoices/", params))["results"]]
        self.assertEqual(names(payment_status="unpaid"), ["INV-1"])                    # INV-9: other branch
        self.assertEqual(names(payment_status="partial"), ["INV-2"])
        self.assertEqual(names(payment_status="paid"), ["INV-3"])
        self.assertEqual(self.fin.get("/api/v1/invoices/", {"payment_status": "late"}).status_code, 400)
        totals = data(self.fin.get("/api/v1/invoices/", {"payment_status": "partial"}))["totals"]
        self.assertEqual((totals["amount_paid"][0]["amount"], totals["balance"][0]["amount"]), (Decimal("40.00"), Decimal("60.00")))
