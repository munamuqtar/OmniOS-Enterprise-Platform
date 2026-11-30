import datetime
from decimal import Decimal
from django.db import models
from apps.organizations.models import TimeStampedModel

ZERO = Decimal("0")

class BankAccount(TimeStampedModel):
    """Where a branch receives money ("My Bank", "Salaam Bank"). The balance is never stored: it is the opening
    balance plus the confirmed and reconciled payments into this account (see services.bank_balances)."""
    name = models.CharField(max_length=100)
    account_number = models.CharField(max_length=50, blank=True)
    currency = models.CharField(max_length=3)
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="bank_accounts")
    opening_balance = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    active = models.BooleanField(default=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["branch__name", "name"]
        constraints = [models.UniqueConstraint(fields=["branch", "name"], name="uniq_bank_account_name_per_branch")]

    def __str__(self):
        return f"{self.name} ({self.currency})"


class FinanceOrder(TimeStampedModel):
    """Finance's copy of a confirmed sales order: what is waiting to be invoiced. Lines are the sales order's."""
    class Status(models.TextChoices):
        TO_INVOICE = "to_invoice", "To invoice"
        INVOICED = "invoiced", "Invoiced"

    number = models.CharField(max_length=30, unique=True, editable=False)
    sales_order = models.OneToOneField("sales.SalesOrder", on_delete=models.PROTECT, related_name="finance_order")
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="finance_orders")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="finance_orders")
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="finance_orders")
    currency = models.CharField(max_length=3, default="USD")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TO_INVOICE)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"])]

    def __str__(self):
        return self.number


class Invoice(TimeStampedModel):
    class Source(models.TextChoices):
        TIMESHEETS = "timesheets", "Approved timesheets"
        ORDER = "order", "Sales order"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        PARTIALLY_PAID = "partially_paid", "Partially Paid"
        PAID = "paid", "Paid"
        OVERDUE = "overdue", "Overdue"
        CANCELLED = "cancelled", "Cancelled"

    invoice_number = models.CharField(max_length=30, unique=True, editable=False)
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="invoices")
    branch = models.ForeignKey("branches.Branch", on_delete=models.PROTECT, related_name="invoices")
    project = models.ForeignKey("projects.Project", on_delete=models.PROTECT, related_name="invoices")
    issue_date = models.DateField(default=datetime.date.today)
    due_date = models.DateField()
    currency = models.CharField(max_length=3, default="USD")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)   # amount
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)    # percent
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    amount_paid = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    balance = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.DRAFT)
    cancel_reason = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    invoice_source = models.CharField(max_length=12, choices=Source.choices, default=Source.TIMESHEETS)
    order = models.ForeignKey(FinanceOrder, null=True, blank=True, on_delete=models.PROTECT, related_name="invoices")
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"]), models.Index(fields=["due_date"])]

    def __str__(self):
        return self.invoice_number

class InvoiceItem(TimeStampedModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)      # billed hours
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)    # hourly rate
    unit = models.CharField(max_length=10, blank=True)
    tax_name = models.CharField(max_length=100, blank=True)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)   # empty: invoice rate
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)

class InvoiceStatusHistory(TimeStampedModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=14, blank=True)
    to_status = models.CharField(max_length=14)
    changed_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)

class Payment(TimeStampedModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        CONFIRMED = "confirmed", "Confirmed"
        RECONCILED = "reconciled", "Reconciled"
        REJECTED = "rejected", "Rejected"

    class Method(models.TextChoices):
        BANK_TRANSFER = "bank_transfer", "Bank Transfer"
        CASH = "cash", "Cash"
        MOBILE_MONEY = "mobile_money", "Mobile Money"
        CARD = "card", "Card"
        CHEQUE = "cheque", "Cheque"

    payment_number = models.CharField(max_length=30, unique=True, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="payments")
    bank_account = models.ForeignKey(BankAccount, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    method = models.CharField(max_length=14, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True)
    payment_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.CONFIRMED)
    notes = models.TextField(blank=True)
    reject_reason = models.TextField(blank=True)
    recorded_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    reconciled_by = models.ForeignKey("accounts.User", null=True, blank=True,
                                      on_delete=models.SET_NULL, related_name="+")
    reconciled_at = models.DateTimeField(null=True, blank=True)
    # One "Register payment" dialog = one key: a double click or a resent request finds it and records nothing.
    idempotency_key = models.CharField(max_length=64, null=True, blank=True, unique=True)

    class Meta:
        indexes = [models.Index(fields=["invoice", "status"])]
        constraints = [models.UniqueConstraint(
            fields=["invoice", "reference"], condition=~models.Q(status="rejected") & ~models.Q(reference=""),
            name="uniq_active_payment_reference")]