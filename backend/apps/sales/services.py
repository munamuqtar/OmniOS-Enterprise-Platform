import datetime
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from apps.core.money import money, line_tax, taxed_totals
from apps.notifications import events
from .models import Quote, QuoteItem, QuoteApproval, SalesOrder, SalesOrderLine

EDITABLE = {"draft", "rejected", "expired"}
EXPIRABLE = ("draft", "pending_approval", "rejected")
ITEM_FIELDS = ("description", "quantity", "unit", "unit_price", "tax")


def mark_expired():
    """Open quotations past their expiration date become Expired (run on quotation requests)."""
    Quote.objects.filter(status__in=EXPIRABLE, valid_until__lt=datetime.date.today()).update(
        status="expired", updated_at=timezone.now())


def _effective_rate(item, quote):
    return item.tax_rate if item.tax_rate is not None else quote.tax_rate


def recalc(quote):
    """All totals are calculated server-side only."""
    items = list(quote.items.all())
    for it in items:
        it.line_total = money(it.quantity * it.unit_price)
        it.tax_amount = line_tax(it.line_total, _effective_rate(it, quote))
        it.save(update_fields=["line_total", "tax_amount"])
    quote.subtotal, quote.tax, quote.total = taxed_totals(
        [(it.line_total, _effective_rate(it, quote)) for it in items], quote.discount)
    quote.save(update_fields=["subtotal", "tax", "total", "updated_at"])


def _next_number(model, field, prefix):
    stem = f"{prefix}-{datetime.date.today().year}-"
    last = model.objects.filter(**{f"{field}__startswith": stem}).order_by(f"-{field}").first()
    n = int(getattr(last, field).split("-")[-1]) + 1 if last else 1
    return f"{stem}{n:05d}"


def next_quote_number():
    return _next_number(Quote, "quote_number", "QT")


def _add_items(quote, items):
    for raw in items:
        data = {k: raw[k] for k in ITEM_FIELDS if k in raw}
        tax = data.get("tax")
        if tax is not None:                      # the tax name and rate used at this moment are kept
            data["tax_name"], data["tax_rate"] = tax.name, tax.rate
        QuoteItem.objects.create(quote=quote, **data)


def _fill_customer(quote):
    client = quote.client
    if client is not None:
        quote.customer_name = quote.customer_name or client.name
        quote.customer_email = quote.customer_email or client.email


@transaction.atomic
def create_quote(user, items, new_customer=None, **fields):
    """A typed-in customer is created here, so a quotation that fails also leaves no customer behind."""
    if new_customer is not None:
        from apps.crm.models import Client
        from .serializers import duplicate_customer_error
        dup = duplicate_customer_error(fields["branch"], new_customer["name"], new_customer["email"])
        if dup:                                              # checked again inside the transaction
            raise ValidationError(dup)
        fields["client"] = Client.objects.create(
            name=new_customer["name"], contact_person=new_customer["name"], email=new_customer["email"],
            phone=new_customer["phone"], branch=fields["branch"], created_by=user)
    quote = Quote(created_by=user, salesperson=user, quote_number=next_quote_number(), **fields)
    _fill_customer(quote)
    quote.save()
    _add_items(quote, items)
    recalc(quote)
    return quote


@transaction.atomic
def update_quote(quote, items, **fields):
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.status not in EDITABLE:
        raise ValidationError({"status": [f"A {quote.get_status_display().lower()} quotation cannot be edited."]})
    for k, v in fields.items():
        setattr(quote, k, v)
    if quote.status == "expired":
        quote.status = "draft"                   # a new expiration date reopens it
    _fill_customer(quote)
    quote.save()
    if items is not None:
        quote.items.all().delete()
        _add_items(quote, items)
    recalc(quote)
    return quote


@transaction.atomic
def submit(quote, user):
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.status not in EDITABLE:
        raise ValidationError({"status": [f"Only draft or rejected quotes can be submitted (current: {quote.status})."]})
    if not quote.items.exists():
        raise ValidationError({"items": ["Add at least one item before submitting."]})
    if quote.valid_until < datetime.date.today():
        raise ValidationError({"valid_until": ["The expiration date is in the past."]})
    if quote.total <= 0:
        raise ValidationError({"total": ["Quote total must be greater than zero."]})
    if quote.status == "rejected":
        quote.revision += 1          # corrected resubmission = new revision, new approval
    QuoteApproval.objects.create(quote=quote, revision=quote.revision, decision="submitted", actor=user)
    quote.status = "pending_approval"
    quote.save()
    events.quote_submitted(quote, user)
    return quote


def _check_approver(quote, user):
    """A Sales Manager of the branch confirms the quotations of the sales employees. Nobody confirms their
    own; a Sales Manager's own quotations are confirmed by a Super Admin."""
    author = quote.salesperson or quote.created_by
    if author is not None and author.pk == user.pk:
        raise PermissionDenied("You cannot approve or reject your own quotation.")
    if user.is_super_admin:
        return
    if author is not None and (author.is_super_admin or "sales_manager" in author.role_codes):
        raise PermissionDenied("A Sales Manager's quotation is confirmed by a Super Admin.")
    if not ("sales_manager" in user.role_codes and quote.branch_id in user.branch_ids()):
        raise PermissionDenied("Only the Sales Manager of this branch can confirm quotations.")


def _customer_of(quote):
    return quote.client or (quote.lead.converted_client if quote.lead_id else None)


@transaction.atomic
def approve(quote, user):
    """Approving a quotation confirms it, and hands it over to Projects and Finance in the same transaction."""
    quote = Quote.objects.select_for_update().select_related("branch").get(pk=quote.pk)
    if quote.status != "pending_approval":
        raise ValidationError({"status": ["Only quotes waiting for approval can be approved."]})
    _check_approver(quote, user)
    if quote.valid_until < datetime.date.today():
        raise ValidationError({"valid_until": ["This quotation has expired. Ask the salesperson to update it."]})
    client = _customer_of(quote)
    if client is None:
        raise ValidationError({"client": ["Convert the lead to a customer before confirming the quotation."]})
    QuoteApproval.objects.create(quote=quote, revision=quote.revision, decision="approved", actor=user)
    quote.status, quote.client, quote.confirmed_at = "approved", client, timezone.now()
    _fill_customer(quote)
    quote.save()
    events.quote_decided(quote, user, True)
    hand_over(quote, user)
    return quote


def _project_name(quote):
    if quote.opportunity_id:
        return quote.opportunity.name[:200]
    return f"{quote.client.name} ({quote.quote_number})"[:200]


def hand_over(quote, user):
    """Sales Order, Project and Finance Order for a confirmed quotation, exactly once.
    Called inside approve(), which holds the row lock on the quote."""
    from apps.finance import services as finance_services
    from apps.projects import services as project_services

    existing = SalesOrder.objects.filter(quote=quote).first()
    if existing:
        return existing
    order = SalesOrder.objects.create(
        order_number=_next_number(SalesOrder, "order_number", "SO"), quote=quote, client=quote.client,
        branch=quote.branch, currency=quote.currency, subtotal=quote.subtotal, discount=quote.discount,
        tax=quote.tax, total=quote.total, created_by=user)
    for it in quote.items.all():
        SalesOrderLine.objects.create(
            order=order, description=it.description, quantity=it.quantity, unit=it.unit, unit_price=it.unit_price,
            tax_name=it.tax_name, tax_rate=_effective_rate(it, quote), tax_amount=it.tax_amount,
            line_total=it.line_total)
    project = project_services.create_handover_project(
        name=_project_name(quote), client=quote.client, branch=quote.branch, budget=quote.total,
        description=f"Handed over from quotation {quote.quote_number} (order {order.order_number}).", user=user)
    order.project = project
    order.save(update_fields=["project", "updated_at"])
    quote.converted_project = project
    quote.save(update_fields=["converted_project", "updated_at"])
    finance_order = finance_services.create_finance_order(order, user)
    events.order_handed_over(order, project, finance_order, user)
    return order


@transaction.atomic
def reject(quote, user, reason):
    if not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to reject a quotation."]})
    quote = Quote.objects.select_for_update().select_related("branch").get(pk=quote.pk)
    if quote.status != "pending_approval":
        raise ValidationError({"status": ["Only quotes waiting for approval can be rejected."]})
    _check_approver(quote, user)
    QuoteApproval.objects.create(quote=quote, revision=quote.revision, decision="rejected",
                                 actor=user, reason=reason)
    quote.status = "rejected"
    quote.save()
    events.quote_decided(quote, user, False, reason)
    return quote


@transaction.atomic
def revise(quote, user):
    """Reopen a confirmed quote as a new draft revision. Not possible once it became an order."""
    quote = Quote.objects.select_for_update().get(pk=quote.pk)
    if quote.status != "approved":
        raise ValidationError({"status": ["Only confirmed quotes need to be reopened for revision."]})
    if SalesOrder.objects.filter(quote=quote).exists():
        raise ValidationError({"status": ["This quotation is already a sales order and cannot be revised."]})
    quote.status = "draft"
    quote.revision += 1
    quote.save()
    return quote


@transaction.atomic
def convert_to_project(quote, user, manager, name, start_date, end_date, description=""):
    """Kept for quotations approved before automatic hand-over existed."""
    from apps.projects.models import Project
    from apps.projects import services as project_services

    quote = Quote.objects.select_for_update().get(pk=quote.pk)     # no select_related: nullable FKs
    if quote.status != "approved":
        raise ValidationError({"status": ["Only approved quotes can be converted to a project."]})
    if quote.converted_project_id:
        raise ValidationError({"status": ["This quote has already been converted to a project."]})
    client = _customer_of(quote)
    if not client:
        raise ValidationError({"client": ["Convert the lead to a client first, then convert the quote."]})
    project_services.check_manager(manager, quote.branch)

    project = Project.objects.create(
        project_code=project_services.next_project_code(), name=name, client=client,
        branch=quote.branch, manager=manager, description=description,
        start_date=start_date, end_date=end_date, budget=quote.total, created_by=user)
    quote.converted_project = project
    if not quote.client_id:
        quote.client = client
    quote.save()
    events.project_manager_assigned(project, user)
    return quote, project
