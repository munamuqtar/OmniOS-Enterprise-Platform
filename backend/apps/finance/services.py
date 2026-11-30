import datetime
from collections import defaultdict
from decimal import Decimal
from django.db import transaction
from django.db.models import DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from apps.core.money import money, line_tax, taxed_totals
from apps.timesheets.models import Timesheet
from .models import BankAccount, FinanceOrder, Invoice, InvoiceItem, InvoiceStatusHistory, Payment
from apps.notifications import events      

ZERO = Decimal("0")
PAYABLE = ("issued", "partially_paid", "overdue")
COUNTED = ("confirmed", "reconciled")          # payment statuses that reduce the balance

def _next_number(model, field, prefix):
    stem = f"{prefix}-{datetime.date.today().year}-"
    last = model.objects.filter(**{f"{field}__startswith": stem}).order_by(f"-{field}").first()
    n = int(getattr(last, field).split("-")[-1]) + 1 if last else 1
    return f"{stem}{n:05d}"

def _set_status(inv, new, user=None, reason=""):
    """Every invoice status change is tracked."""
    if inv.status != new:
        InvoiceStatusHistory.objects.create(invoice=inv, from_status=inv.status, to_status=new,
                                            changed_by=user, reason=reason)
        inv.status = new

# ---------- invoice building ----------

def build_items(inv, timesheet_ids, hourly_rate):
    ids = set(timesheet_ids)
    sheets = list(Timesheet.objects.select_for_update(of=("self",)).filter(id__in=ids).select_related("task__parent"))
    if len(sheets) != len(ids):
        raise ValidationError({"timesheet_ids": ["One or more timesheets do not exist."]})
    for s in sheets:
        if s.project_id != inv.project_id:
            raise ValidationError({"timesheet_ids": ["All timesheets must belong to the invoice's project."]})
        if s.status != "approved":
            raise ValidationError({"timesheet_ids": ["Only approved timesheets can be invoiced."]})
        if s.invoice_item_id:
            raise ValidationError({"timesheet_ids": ["A timesheet is already billed on another invoice."]})
    groups = defaultdict(list)
    for s in sheets:                       # one line per task: a subtask's hours go on its parent task's line
        groups[s.task.parent_id or s.task_id].append(s)
    for group in groups.values():
        hours = sum((s.hours for s in group), ZERO)
        item = InvoiceItem.objects.create(
            invoice=inv, description=f"{(group[0].task.parent or group[0].task).title} ({len(group)} approved timesheet entries)",
            quantity=hours, unit_price=hourly_rate, line_total=money(hours * hourly_rate))
        Timesheet.objects.filter(id__in=[s.id for s in group]).update(invoice_item=item)

def recalc_totals(inv):
    """All invoice totals are calculated server-side. Lines without their own tax use the invoice rate."""
    items = list(inv.items.all())
    rate = lambda i: i.tax_rate if i.tax_rate is not None else inv.tax_rate
    for i in items:
        i.tax_amount = line_tax(i.line_total, rate(i))
        i.save(update_fields=["tax_amount"])
    inv.subtotal, inv.tax, inv.total = taxed_totals([(i.line_total, rate(i)) for i in items], inv.discount)
    inv.amount_paid = ZERO
    inv.balance = inv.total
    inv.save()

@transaction.atomic
def create_invoice(user, timesheet_ids, hourly_rate, project, due_date, issue_date=None, **fields):
    inv = Invoice.objects.create(
        invoice_number=_next_number(Invoice, "invoice_number", "INV"),
        client=project.client, branch=project.branch, project=project,
        issue_date=issue_date or datetime.date.today(), due_date=due_date, created_by=user, **fields)
    build_items(inv, timesheet_ids, hourly_rate)
    recalc_totals(inv)
    InvoiceStatusHistory.objects.create(invoice=inv, from_status="", to_status="draft",
                                        changed_by=user, reason="Created")
    return inv

@transaction.atomic
def update_invoice(invoice, timesheet_ids=None, hourly_rate=None, **fields):
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status != "draft":
        raise ValidationError({"status": ["Only draft invoices can be edited."]})
    for k, v in fields.items():
        setattr(inv, k, v)
    inv.save()
    if timesheet_ids is not None:
        if inv.invoice_source == "order":
            raise ValidationError({"timesheet_ids": ["This invoice was created from an order; its lines come from the order."]})
        inv.items.all().delete()                 # SET_NULL frees the old timesheets
        build_items(inv, timesheet_ids, hourly_rate)
    recalc_totals(inv)
    return inv

# ---------- orders handed over from Sales ----------

def _set_order_status(order, status):
    order.status = status
    order.save(update_fields=["status", "updated_at"])
    so = order.sales_order
    so.status = "invoiced" if status == "invoiced" else "confirmed"
    so.save(update_fields=["status", "updated_at"])

def create_finance_order(sales_order, user):
    """Called from the quotation hand-over, inside its transaction."""
    return FinanceOrder.objects.create(
        number=_next_number(FinanceOrder, "number", "FO"), sales_order=sales_order, client=sales_order.client,
        branch=sales_order.branch, project=sales_order.project, currency=sales_order.currency,
        subtotal=sales_order.subtotal, discount=sales_order.discount, tax=sales_order.tax,
        total=sales_order.total, created_by=user)

@transaction.atomic
def create_invoice_from_order(order, user, due_date, issue_date=None, notes=""):
    fo = FinanceOrder.objects.select_for_update().select_related("sales_order").get(pk=order.pk)
    if fo.status != "to_invoice":
        raise ValidationError({"status": [f"Only orders to invoice can be invoiced (current: {fo.get_status_display()})."]})
    if fo.invoices.exclude(status="cancelled").exists():
        raise ValidationError({"status": ["This order already has an invoice."]})
    issue_date = issue_date or datetime.date.today()
    if due_date < issue_date:
        raise ValidationError({"due_date": ["Due date cannot be before the issue date."]})
    inv = Invoice.objects.create(
        invoice_number=_next_number(Invoice, "invoice_number", "INV"), client=fo.client, branch=fo.branch,
        project=fo.project, issue_date=issue_date, due_date=due_date, currency=fo.currency,
        discount=fo.discount, tax_rate=ZERO, notes=notes, invoice_source="order", order=fo, created_by=user)
    for line in fo.sales_order.lines.all():
        InvoiceItem.objects.create(
            invoice=inv, description=line.description, quantity=line.quantity, unit=line.unit,
            unit_price=line.unit_price, line_total=line.line_total, tax_name=line.tax_name, tax_rate=line.tax_rate)
    recalc_totals(inv)
    InvoiceStatusHistory.objects.create(invoice=inv, from_status="", to_status="draft", changed_by=user,
                                        reason=f"Created from order {fo.number}")
    _set_order_status(fo, "invoiced")
    return inv

# ---------- invoice lifecycle ----------

@transaction.atomic
def issue(invoice, user):
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status != "draft":
        raise ValidationError({"status": [f"Only draft invoices can be issued (current: {inv.status})."]})
    if not inv.items.exists() or inv.total <= 0:
        raise ValidationError({"items": ["An invoice needs billed work and a total above zero."]})
    if inv.due_date < inv.issue_date:
        raise ValidationError({"due_date": ["Due date cannot be before the issue date."]})
    _set_status(inv, "issued", user, "Issued")
    inv.amount_paid, inv.balance = ZERO, inv.total
    inv.save()
    events.invoice_issued(inv, user)
    return inv

@transaction.atomic
def cancel(invoice, user, reason):
    if not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to cancel an invoice."]})
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status in ("paid", "cancelled"):
        raise ValidationError({"status": [f"A {inv.status} invoice cannot be cancelled."]})
    if inv.payments.exclude(status="rejected").exists():
        raise ValidationError({"status": ["Reject the payments on this invoice before cancelling it."]})
    Timesheet.objects.filter(invoice_item__invoice=inv).update(invoice_item=None)   # work becomes billable again
    _set_status(inv, "cancelled", user, reason)
    inv.cancel_reason, inv.balance = reason, ZERO
    inv.save()
    if inv.order_id:                                       # the order can be invoiced again
        _set_order_status(inv.order, "to_invoice")
    return inv

def derive_status(inv):
    if inv.status in ("draft", "cancelled"):
        return inv.status
    if inv.balance <= 0:
        return "paid"
    if inv.due_date < datetime.date.today():
        return "overdue"
    return "partially_paid" if inv.amount_paid > 0 else "issued"

def recalc_invoice(inv, user=None, reason=""):
    """Balance and status come only from confirmed/reconciled payments."""
    paid = inv.payments.filter(status__in=COUNTED).aggregate(s=Sum("amount"))["s"] or ZERO
    inv.amount_paid = money(paid)
    inv.balance = max(money(inv.total - inv.amount_paid), ZERO)
    _set_status(inv, derive_status(inv), user, reason)
    inv.save()

# Payment status of an invoice, from the money only (its workflow status is separate):
# Unpaid = nothing confirmed yet, Partial = some confirmed and a balance left, Paid = nothing left to pay.
PAYMENT_STATUSES = ("unpaid", "partial", "paid")
PAYMENT_STATUS_Q = {
    "unpaid": Q(amount_paid__lte=0),
    "partial": Q(amount_paid__gt=0, balance__gt=0),
    "paid": Q(amount_paid__gt=0, balance__lte=0),
}


def payment_status(inv):
    if inv.amount_paid <= 0:
        return "unpaid"
    return "paid" if inv.balance <= 0 else "partial"


def mark_overdue():
    """Called on invoice requests and by the `mark_overdue` command (run it daily from cron)."""
    due = Invoice.objects.filter(status__in=("issued", "partially_paid"),
                                 due_date__lt=datetime.date.today(), balance__gt=0)
    for inv in due:
        _set_status(inv, "overdue", None, "Past due date")
        inv.save()

# ---------- bank accounts ----------

def sees_bank_balances(user):
    """The Finance role and the Super Admin see bank accounts and balances; Finance-department Employees do not."""
    return user.is_super_admin or "finance" in user.role_codes


def with_balance(accounts):
    """Annotates received (confirmed and reconciled payments into the account) and balance (opening + received).
    Pending and rejected payments never count. Nothing is stored: it is always computed from the payments."""
    money_field = DecimalField(max_digits=16, decimal_places=2)
    return accounts.annotate(
        received=Coalesce(Sum("payments__amount", filter=Q(payments__status__in=COUNTED)), Value(ZERO),
                          output_field=money_field),
    ).annotate(balance=ExpressionWrapper(F("opening_balance") + F("received"), output_field=money_field))


def _check_bank(bank, inv):
    """The money goes into an active account of the invoice's branch, in the invoice's currency (no conversion)."""
    if bank is None:
        raise ValidationError({"bank_account": ["Choose the bank account that received the money."]})
    errors = []
    if not bank.active:
        errors.append("This bank account is inactive.")
    if bank.branch_id != inv.branch_id:
        errors.append("The bank account must belong to the invoice's branch.")
    if bank.currency != inv.currency:
        errors.append(f"The bank account is in {bank.currency} but the invoice is in {inv.currency}. "
                      "Pick an account in the invoice's currency.")
    if errors:
        raise ValidationError({"bank_account": errors})


# ---------- payments ----------

def _pending_total(inv, exclude=None):
    qs = inv.payments.filter(status="pending")
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    return qs.aggregate(s=Sum("amount"))["s"] or ZERO


def _check_capacity(inv, amount, pending=ZERO):
    """Never more than the outstanding balance, counting payments that are still waiting for confirmation."""
    room = money(inv.balance - pending)
    if amount > room:
        detail = f" ({pending} more is already recorded and waiting for confirmation)" if pending else ""
        raise ValidationError({"amount": [
            f"Amount exceeds the outstanding balance of {room} {inv.currency}{detail}. Overpayments are not allowed."]})

def _lock_payable(invoice):
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if inv.status not in PAYABLE:
        raise ValidationError({"invoice": ["Payments apply only to issued, partially paid or overdue invoices."]})
    return inv

@transaction.atomic
def record_payment(user, invoice, amount, method, reference, payment_date, bank_account=None,
                   notes="", initial_status="confirmed", idempotency_key=None):
    inv = _lock_payable(invoice)
    _check_bank(bank_account, inv)
    reference = (reference or "").strip()
    if reference and Payment.objects.filter(invoice=inv, reference__iexact=reference).exclude(status="rejected").exists():
        raise ValidationError({"reference": ["This reference was already recorded on this invoice."]})
    _check_capacity(inv, amount, _pending_total(inv))
    payment = Payment.objects.create(
        payment_number=_next_number(Payment, "payment_number", "PAY"), invoice=inv, client=inv.client,
        bank_account=bank_account,
        amount=money(amount), method=method, reference=reference, payment_date=payment_date,
        status=initial_status, notes=notes, recorded_by=user, idempotency_key=idempotency_key or None)
    if initial_status == "confirmed":
        recalc_invoice(inv, user, f"Payment {payment.payment_number} recorded")
    events.payment_recorded(payment, user)
    return payment

ALREADY_PAID = "This invoice is already paid."
ALREADY_REGISTERED = "This payment was already registered (the request was sent twice)."


@transaction.atomic
def register_payment(user, invoice, amount, method, payment_date, bank_account=None, reference="", notes="",
                     idempotency_key=None):
    """"Register payment" on an invoice: record the payment and confirm it in one transaction, so the invoice is at
    once Partial or Paid. The invoice row is locked first, so two clicks or a resent request are handled one after
    the other: the second finds its key (or a paid invoice) and records nothing."""
    inv = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if idempotency_key and Payment.objects.filter(idempotency_key=idempotency_key).exists():
        raise ValidationError({"payment": [ALREADY_REGISTERED]})
    if inv.status == "paid" or (inv.status in PAYABLE and inv.balance <= 0):
        raise ValidationError({"amount": [ALREADY_PAID]})
    if amount is None or amount <= 0:
        raise ValidationError({"amount": ["Amount must be greater than zero."]})
    payment = record_payment(user, inv, amount, method, reference, payment_date, bank_account=bank_account,
                             notes=notes, initial_status="confirmed", idempotency_key=idempotency_key)
    inv.refresh_from_db()
    return payment, inv


def payment_message(inv):
    """The success message: "Paid in full" or "Partial: 500.00 USD remaining"."""
    return "Paid in full" if payment_status(inv) == "paid" else f"Partial: {inv.balance} {inv.currency} remaining"


@transaction.atomic
def confirm_payment(payment, user):
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status != "pending":
        raise ValidationError({"status": ["Only pending payments can be confirmed."]})
    inv = _lock_payable(payment.invoice)
    _check_capacity(inv, payment.amount)
    payment.status = "confirmed"
    payment.save()
    recalc_invoice(inv, user, f"Payment {payment.payment_number} confirmed")
    return payment

@transaction.atomic
def reject_payment(payment, user, reason):
    if not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to reject a payment."]})
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status not in ("pending", "confirmed"):
        raise ValidationError({"status": [f"A {payment.status} payment cannot be rejected."]})
    inv = Invoice.objects.select_for_update().get(pk=payment.invoice_id)
    payment.status, payment.reject_reason = "rejected", reason
    payment.save()
    recalc_invoice(inv, user, f"Payment {payment.payment_number} rejected: {reason}")
    return payment

@transaction.atomic
def reconcile_payment(payment, user):
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.status != "confirmed":
        raise ValidationError({"status": ["Only confirmed payments can be reconciled."]})
    payment.status, payment.reconciled_by, payment.reconciled_at = "reconciled", user, timezone.now()
    payment.save()
    return payment