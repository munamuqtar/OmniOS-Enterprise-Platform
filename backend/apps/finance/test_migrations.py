import datetime
from decimal import Decimal
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class DefaultBankAccountMigrationTests(TransactionTestCase):
    """0004 gives every existing payment a bank: one "Cash / Main account" per branch and currency."""
    BEFORE = [("finance", "0003_financeorder_sales_order_invoice_order_and_more")]
    AFTER = [("finance", "0004_bank_accounts")]

    def migrate(self, target):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        executor.migrate(target)
        return executor.loader.project_state(target).apps

    def test_existing_payments_get_a_default_account_per_branch_and_currency(self):
        old = self.migrate(self.BEFORE)
        get = old.get_model
        org = get("organizations", "Organization").objects.create(name="Acme", company_code="ACME")
        Branch = get("branches", "Branch")
        a = Branch.objects.create(organization=org, name="A", branch_code="A")
        b = Branch.objects.create(organization=org, name="B", branch_code="B")
        today = datetime.date(2026, 11, 1)
        payments = []
        for n, (branch, currency) in enumerate(((a, "USD"), (a, "USD"), (a, "EUR"), (b, "USD"))):
            client = get("crm", "Client").objects.create(name=f"C{n}", email=f"c{n}@x.com", branch=branch)
            project = get("projects", "Project").objects.create(project_code=f"P{n}", name="P", client=client, branch=branch,
                                                                start_date=today, end_date=today)
            inv = get("finance", "Invoice").objects.create(invoice_number=f"INV-{n}", client=client, branch=branch,
                                                           project=project, due_date=today, currency=currency,
                                                           total=Decimal("100"), balance=Decimal("100"), status="issued")
            payments.append(get("finance", "Payment").objects.create(
                payment_number=f"PAY-{n}", invoice=inv, client=client, amount=Decimal("10"), method="cash",
                reference=f"R{n}", payment_date=today, status="confirmed").pk)

        new = self.migrate(self.AFTER)
        Account, Payment = new.get_model("finance", "BankAccount"), new.get_model("finance", "Payment")
        accounts = {(x.branch.name, x.name, x.currency, x.opening_balance, x.active) for x in Account.objects.select_related("branch")}
        self.assertEqual(accounts, {("A", "Cash / Main account (EUR)", "EUR", Decimal("0.00"), True),
                                    ("A", "Cash / Main account (USD)", "USD", Decimal("0.00"), True),
                                    ("B", "Cash / Main account", "USD", Decimal("0.00"), True)})
        for p in Payment.objects.filter(pk__in=payments).select_related("bank_account", "invoice"):
            self.assertEqual((p.bank_account.branch_id, p.bank_account.currency), (p.invoice.branch_id, p.invoice.currency))
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())     # leave the schema at the latest state
