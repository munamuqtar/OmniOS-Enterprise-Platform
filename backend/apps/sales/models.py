import datetime
from decimal import Decimal
from django.db import models
from apps.organizations.models import TimeStampedModel
from apps.branches.models import Branch

ZERO = Decimal("0")


class Tax(TimeStampedModel):
    """A tax rate offered in one branch. Super Admin manages them; Sales picks active ones."""
    name = models.CharField(max_length=100)
    rate = models.DecimalField(max_digits=5, decimal_places=2)            # percent
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="taxes")
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ["branch__name", "name"]
        constraints = [models.UniqueConstraint(fields=["branch", "name"], name="uniq_tax_name_per_branch")]

    def __str__(self):
        return f"{self.name} ({self.rate}%)"


class Unit(models.TextChoices):
    HOURS = "hours", "Hours"
    DAYS = "days", "Days"
    PIECES = "pieces", "Pieces"
    MONTHS = "months", "Months"


class Quote(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        PENDING_APPROVAL = "pending_approval", "Waiting approval"
        APPROVED = "approved", "Confirmed"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"

    quote_number = models.CharField(max_length=30, unique=True, editable=False)
    client = models.ForeignKey("crm.Client", null=True, blank=True, on_delete=models.PROTECT, related_name="quotes")
    lead = models.ForeignKey("crm.Lead", null=True, blank=True, on_delete=models.PROTECT, related_name="quotes")
    opportunity = models.ForeignKey("crm.Opportunity", null=True, blank=True,
                                    on_delete=models.SET_NULL, related_name="quotes")
    customer_name = models.CharField(max_length=200, blank=True)
    customer_email = models.EmailField(blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="quotes")
    currency = models.CharField(max_length=3, default="USD")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)   # untaxed
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)   # amount
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)    # for lines without a tax
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    valid_until = models.DateField()                                                # the expiration date
    payment_terms = models.CharField(max_length=200, blank=True)
    notes = models.TextField(blank=True)
    revision = models.PositiveIntegerField(default=1)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="quotes_created")
    salesperson = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="quotes_sold")        # who made it; set by the server
    converted_project = models.ForeignKey("projects.Project", null=True, blank=True,
                                          on_delete=models.SET_NULL, related_name="source_quotes")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"])]

    def __str__(self):
        return self.quote_number


class QuoteItem(TimeStampedModel):
    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="items")
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECES)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    tax = models.ForeignKey(Tax, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    tax_name = models.CharField(max_length=100, blank=True)                          # copied when saved
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)  # quantity x unit price

    class Meta:
        ordering = ["created_at"]


class QuoteApproval(TimeStampedModel):
    class Decision(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    quote = models.ForeignKey(Quote, on_delete=models.CASCADE, related_name="approvals")
    revision = models.PositiveIntegerField()
    decision = models.CharField(max_length=10, choices=Decision.choices)
    actor = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)


class SalesOrder(TimeStampedModel):
    """Created exactly once, when a quotation is confirmed. Read-only for Sales."""
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        INVOICED = "invoiced", "Invoiced"

    order_number = models.CharField(max_length=30, unique=True, editable=False)
    quote = models.OneToOneField(Quote, on_delete=models.PROTECT, related_name="sales_order")
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="sales_orders")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="sales_orders")
    order_date = models.DateField(default=datetime.date.today)
    currency = models.CharField(max_length=3, default="USD")
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    discount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    tax = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CONFIRMED)
    project = models.OneToOneField("projects.Project", null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="sales_order")
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"])]

    def __str__(self):
        return self.order_number


class SalesOrderLine(TimeStampedModel):
    order = models.ForeignKey(SalesOrder, on_delete=models.CASCADE, related_name="lines")
    description = models.CharField(max_length=255)
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.PIECES)
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    tax_name = models.CharField(max_length=100, blank=True)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ZERO)     # the rate actually applied
    tax_amount = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)
    line_total = models.DecimalField(max_digits=14, decimal_places=2, default=ZERO)

    class Meta:
        ordering = ["created_at"]
