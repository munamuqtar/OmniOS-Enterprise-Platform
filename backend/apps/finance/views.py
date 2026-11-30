import datetime
import uuid
import django_filters
from decimal import Decimal
from django.db.models import Count, Sum
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.core.filters import ListTotalsMixin
from apps.core.mixins import BranchScopedMixin
from apps.core.responses import ok
from apps.timesheets.models import Timesheet
from .models import BankAccount, FinanceOrder, Invoice, Payment
from .serializers import (InvoiceSerializer, CancelSerializer, InvoiceHistorySerializer, PaymentSerializer,
                          FinanceOrderSerializer, InvoiceFromOrderSerializer, BankAccountSerializer,
                          BankOptionSerializer, RegisterPaymentSerializer)
from . import services

def is_finance(u):
    return u.is_super_admin or "finance" in u.role_codes


def is_finance_team(u):
    """An Employee of the Finance department (not the Finance role)."""
    return "finance_team" in u.access

class FinanceOnly(BasePermission):
    """Finance and Super Admin: everything. Employees of the Finance department: read only."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        return is_finance(u) or (request.method in SAFE_METHODS and "finance_team" in u.access)

class FinanceOrTeam(BasePermission):
    """Finance, Super Admin and Finance-department Employees (creating an invoice from an order to invoice)."""
    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (is_finance(u) or is_finance_team(u))


class InvoicePermission(BasePermission):
    """Finance and Super Admin: full. Sales and Project Manager: read only (limited scope)."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if is_finance(u):
            return True
        return request.method in SAFE_METHODS and bool(u.access & {"sales_manager", "project_manager", "finance_team"})

class InvoiceFilter(django_filters.FilterSet):
    payment_status = django_filters.ChoiceFilter(choices=[(s, s.title()) for s in services.PAYMENT_STATUSES],
                                                 method="filter_payment_status", label="Unpaid, partial or paid")

    class Meta:
        model = Invoice
        fields = {"status": ["exact", "in"], "branch": ["exact"], "client": ["exact"], "project": ["exact"],
                  "currency": ["exact"], "invoice_source": ["exact"], "order": ["exact"]}

    def filter_payment_status(self, qs, name, value):
        return qs.filter(services.PAYMENT_STATUS_Q[value]) if value else qs


class InvoiceViewSet(ListTotalsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Invoice.objects.select_related("client", "project", "branch") \
                              .prefetch_related("items").order_by("-created_at")
    serializer_class = InvoiceSerializer
    permission_classes = [InvoicePermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["invoice_number", "client__name", "project__name", "project__project_code"]
    filterset_class = InvoiceFilter
    totals_fields = (("total", "currency"), ("amount_paid", "currency"), ("balance", "currency"))

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        services.mark_overdue()

    def get_queryset(self):
        qs = super().get_queryset()                       # branch isolation first
        u = self.request.user
        if is_finance(u) or u.access & {"sales_manager", "finance_team"}:
            return qs
        return qs.filter(project__manager=u)              # Project Manager: only projects they manage

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        ids, rate = data.pop("timesheet_ids"), data.pop("hourly_rate")
        inv = services.create_invoice(request.user, ids, rate, **data)
        return ok(self.get_serializer(inv).data, "Invoice created", status=201)

    def update(self, request, *args, **kwargs):
        inv = self.get_object()
        s = self.get_serializer(inv, data=request.data, partial=kwargs.get("partial", False))
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        ids, rate = data.pop("timesheet_ids", None), data.pop("hourly_rate", None)
        inv = services.update_invoice(inv, ids, rate, **data)
        return ok(self.get_serializer(inv).data, "Invoice updated")

    @action(detail=True, methods=["post"])
    def issue(self, request, pk=None):
        return ok(self.get_serializer(services.issue(self.get_object(), request.user)).data, "Invoice issued")

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        s = CancelSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        inv = services.cancel(self.get_object(), request.user, s.validated_data["reason"])
        return ok(self.get_serializer(inv).data, "Invoice cancelled")

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        return ok(InvoiceHistorySerializer(self.get_object().history.all(), many=True).data)

    @action(detail=True, methods=["post"], url_path="register-payment", permission_classes=[FinanceOrTeam])
    def register_payment(self, request, pk=None):
        """Register a payment on an Unpaid or Partial invoice: recorded and confirmed at once. Finance, the Super Admin
        and Finance-department employees (who may record payments); other roles 403, other branches 404."""
        invoice = self.get_object()
        s = RegisterPaymentSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        payment, inv = services.register_payment(
            request.user, invoice, d["amount"], d["method"], d.get("payment_date") or datetime.date.today(),
            bank_account=d["bank_account"], reference=d.get("reference", ""), notes=d.get("notes", ""),
            idempotency_key=d.get("idempotency_key") or None)
        inv = self.get_queryset().get(pk=inv.pk)
        message = services.payment_message(inv)
        return ok({"invoice": InvoiceSerializer(inv, context={"request": request}).data,
                   "payment": PaymentSerializer(payment, context={"request": request}).data, "message": message},
                  message, status=201)

    @action(detail=True, methods=["get"])
    def payments(self, request, pk=None):
        qs = self.get_object().payments.select_related("invoice", "client").order_by("created_at")
        return ok(PaymentSerializer(qs, many=True, context={"request": request}).data)

    @action(detail=False, methods=["get"], permission_classes=[FinanceOnly])
    def billable(self, request):
        """Approved timesheets of a project that are not billed yet. This is what Finance picks from."""
        try:
            pid = uuid.UUID(str(request.query_params.get("project", "")))
        except ValueError:
            raise ValidationError({"project": ["A valid project id is required."]})
        qs = Timesheet.objects.filter(project_id=pid, status="approved", invoice_item__isnull=True) \
                              .select_related("employee", "task").order_by("work_date")
        if not request.user.is_super_admin:
            qs = qs.filter(project__branch_id__in=request.user.branch_ids())
        rows = [{"id": t.id, "work_date": t.work_date, "hours": t.hours, "task_id": t.task_id,
                 "task": t.task.title, "employee": f"{t.employee.first_name} {t.employee.last_name}"} for t in qs]
        return ok({"count": len(rows), "total_hours": sum((r["hours"] for r in rows), Decimal("0")),
                   "timesheets": rows})

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Financial report. Grouped by currency because amounts in different currencies cannot be added."""
        qs = self.filter_queryset(self.get_queryset()).order_by()
        rows = qs.values("currency", "status").annotate(
            count=Count("id"), total=Sum("total"), paid=Sum("amount_paid"), balance=Sum("balance"))
        return ok(list(rows))

class PaymentFilter(django_filters.FilterSet):
    branch = django_filters.UUIDFilter(field_name="invoice__branch_id")

    class Meta:
        model = Payment
        fields = {"status": ["exact", "in"], "invoice": ["exact"], "client": ["exact"], "method": ["exact"]}


class PaymentPermission(BasePermission):
    """Finance and Super Admin: everything. Finance-department Employees: read, and record payments (always as
    Pending, for the Finance role to confirm). Confirming, rejecting and reconciling stay with the Finance role."""
    message = "Only the Finance role can confirm, reject or reconcile payments."

    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if is_finance(u):
            return True
        if not is_finance_team(u):
            self.message = "You do not have permission to perform this action."
            return False
        return request.method in SAFE_METHODS or view.action == "create"


class PaymentViewSet(ListTotalsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    branch_field = "invoice__branch_id"
    queryset = Payment.objects.select_related("invoice", "client", "bank_account").order_by("-created_at")
    serializer_class = PaymentSerializer
    permission_classes = [PaymentPermission]
    http_method_names = ["get", "post", "head", "options"]
    search_fields = ["payment_number", "reference", "invoice__invoice_number", "client__name"]
    filterset_class = PaymentFilter
    totals_fields = (("amount", "invoice__currency"),)

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        if not is_finance(request.user):
            data["initial_status"] = "pending"       # a Finance employee's payment waits for the Finance role
        payment = services.record_payment(request.user, data.pop("invoice"), **data)
        return ok(self.get_serializer(payment).data, "Payment recorded", status=201)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        p = services.confirm_payment(self.get_object(), request.user)
        return ok(self.get_serializer(p).data, "Payment confirmed")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        s = CancelSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        p = services.reject_payment(self.get_object(), request.user, s.validated_data["reason"])
        return ok(self.get_serializer(p).data, "Payment rejected")

    @action(detail=True, methods=["post"])
    def reconcile(self, request, pk=None):
        p = services.reconcile_payment(self.get_object(), request.user)
        return ok(self.get_serializer(p).data, "Payment reconciled")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Reconciliation status: how many payments and how much money sit in each status."""
        qs = self.filter_queryset(self.get_queryset()).order_by()
        return ok(list(qs.values("status", "invoice__currency").annotate(count=Count("id"), total=Sum("amount"))))

class FinanceOrderViewSet(ListTotalsMixin, BranchScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Orders handed over from Sales. Finance turns each one into an invoice."""
    queryset = FinanceOrder.objects.select_related("client", "branch", "project", "sales_order__quote") \
                                   .prefetch_related("sales_order__lines", "invoices").order_by("-created_at")
    serializer_class = FinanceOrderSerializer
    permission_classes = [FinanceOnly]
    search_fields = ["number", "client__name", "sales_order__order_number", "project__project_code"]
    filterset_fields = ["status", "branch", "client", "currency"]
    totals_fields = (("total", "currency"),)

    @action(detail=True, methods=["post"], url_path="create-invoice", permission_classes=[FinanceOrTeam])
    def create_invoice(self, request, pk=None):
        s = InvoiceFromOrderSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        inv = services.create_invoice_from_order(self.get_object(), request.user, **s.validated_data)
        return ok(InvoiceSerializer(inv, context={"request": request}).data, "Invoice created from the order", status=201)


class BankAccountPermission(BasePermission):
    """Super Admin: everything. Finance role: read accounts and balances of its branches. Finance-department
    Employees: only the selector (id and name), never balances. Everyone else: nothing."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if view.action == "selector":
            if is_finance(u) or is_finance_team(u):
                return True
            self.message = "Only Finance can choose a bank account."
            return False
        if request.method in SAFE_METHODS:
            if is_finance(u):
                return True
            self.message = "Bank accounts and balances are only for the Finance manager and the Super Admin."
            return False
        if u.is_super_admin:
            return True
        self.message = "Only a Super Admin can create or change bank accounts."
        return False


class BankAccountFilter(django_filters.FilterSet):
    class Meta:
        model = BankAccount
        fields = ["id", "branch", "currency", "active"]


class BankAccountViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    """Bank accounts with their computed balance. No delete: deactivate an account instead."""
    queryset = BankAccount.objects.select_related("branch")
    serializer_class = BankAccountSerializer
    permission_classes = [BankAccountPermission]
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    filterset_class = BankAccountFilter
    search_fields = ["name", "account_number"]

    def get_queryset(self):
        return services.with_balance(super().get_queryset()).order_by("branch__name", "name")

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        acc = s.save(created_by=request.user)
        return ok(self.get_serializer(self.get_queryset().get(pk=acc.pk)).data, "Bank account created", status=201)

    def update(self, request, *args, **kwargs):
        s = self.get_serializer(self.get_object(), data=request.data, partial=kwargs.get("partial", False))
        s.is_valid(raise_exception=True)
        acc = s.save()
        return ok(self.get_serializer(self.get_queryset().get(pk=acc.pk)).data, "Bank account saved")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data["totals"] = {"balance": self._balance_totals()}
        return response

    def _balance_totals(self):
        """Money in the listed accounts, per currency (the dashboard's bank cards link here)."""
        sums = {}
        for acc in self.filter_queryset(self.get_queryset()):
            sums[acc.currency] = sums.get(acc.currency, Decimal("0")) + acc.balance
        return [{"currency": c, "amount": sums[c]} for c in sorted(sums)]

    @action(detail=True, methods=["get"])
    def transactions(self, request, pk=None):
        """Every payment into the account. Only confirmed and reconciled ones count in the balance."""
        acc = self.get_object()
        qs = acc.payments.select_related("invoice", "client").order_by("-payment_date", "-created_at")
        return ok({"account": self.get_serializer(acc).data,
                   "payments": PaymentSerializer(qs, many=True, context={"request": request}).data})

    @action(detail=False, methods=["get"])
    def selector(self, request):
        """The payment form's selector: active accounts of the user's branches, filtered by branch and currency."""
        qs = BankAccount.objects.filter(active=True)
        if not request.user.is_super_admin:
            qs = qs.filter(branch_id__in=request.user.branch_ids())
        for key in ("branch", "currency"):
            value = request.query_params.get(key)
            if value:
                if key == "branch":
                    try:
                        value = uuid.UUID(value)
                    except ValueError:
                        raise ValidationError({"branch": ["Invalid branch id."]})
                qs = qs.filter(**{key: value})
        return ok(BankOptionSerializer(qs.order_by("name"), many=True).data)
