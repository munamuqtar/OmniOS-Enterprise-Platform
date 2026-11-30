import django_filters
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.core.filters import ListTotalsMixin
from apps.core.mixins import BranchScopedMixin
from apps.core.responses import ok
from .models import Quote, SalesOrder, Tax
from .serializers import (QuoteSerializer, RejectSerializer, ApprovalSerializer, SalesOrderSerializer,
                          TaxSerializer)
from . import services
from apps.crm.access import own_quotes, quotes_to_confirm, sees_whole_branch
from .serializers import ConvertQuoteSerializer
from apps.projects.serializers import ProjectSerializer

class QuotePermission(BasePermission):
    """Sales and Super Admin: full. Finance: read only (needed for invoicing)."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if u.is_super_admin or "sales" in u.access:
            return True
        return request.method in SAFE_METHODS and "finance" in u.role_codes

class QuoteFilter(django_filters.FilterSet):
    to_confirm = django_filters.BooleanFilter(method="filter_to_confirm", label="Waiting for my decision")

    class Meta:
        model = Quote
        fields = ["status", "branch", "client", "created_by", "salesperson", "currency", "opportunity"]

    def filter_to_confirm(self, qs, name, value):
        return quotes_to_confirm(self.request.user, qs) if value else qs


class QuoteViewSet(BranchScopedMixin, viewsets.ModelViewSet):

    queryset = Quote.objects.select_related("client", "lead", "branch", "created_by", "salesperson", "opportunity",
                                            "sales_order").prefetch_related("items").order_by("-created_at")
    serializer_class = QuoteSerializer
    permission_classes = [QuotePermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["quote_number", "client__name", "lead__name"]
    filterset_class = QuoteFilter

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        services.mark_expired()

    def get_queryset(self):
        qs = super().get_queryset()                       # branch isolation first
        u = self.request.user
        return qs if sees_whole_branch(u) else qs.filter(own_quotes(u))

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        items = data.pop("items")
        quote = services.create_quote(request.user, items, **data)
        return ok(self.get_serializer(quote).data, "Quotation created", status=201)

    def update(self, request, *args, **kwargs):
        quote = self.get_object()
        s = self.get_serializer(quote, data=request.data, partial=kwargs.get("partial", False))
        s.is_valid(raise_exception=True)
        data = dict(s.validated_data)
        items = data.pop("items", None)
        quote = services.update_quote(quote, items, **data)
        return ok(self.get_serializer(quote).data, "Quotation updated")

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return ok(self.get_serializer(services.submit(self.get_object(), request.user)).data,
                  "Submitted for approval")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return ok(self.get_serializer(services.approve(self.get_object(), request.user)).data,
                  "Quotation approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        s = RejectSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        quote = services.reject(self.get_object(), request.user, s.validated_data["reason"])
        return ok(self.get_serializer(quote).data, "Quotation rejected")

    @action(detail=True, methods=["post"])
    def revise(self, request, pk=None):
        return ok(self.get_serializer(services.revise(self.get_object(), request.user)).data,
                  "Quotation reopened for revision")

    @action(detail=True, methods=["post"])
    def convert(self, request, pk=None):
        s = ConvertQuoteSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        quote, project = services.convert_to_project(self.get_object(), request.user, **s.validated_data)
        return ok({"quote": self.get_serializer(quote).data,
                   "project": ProjectSerializer(project, context={"request": request}).data},
                  "Quotation converted to project", status=201)

    @action(detail=True, methods=["get"])
    def approvals(self, request, pk=None):
        return ok(ApprovalSerializer(self.get_object().approvals.select_related("actor"), many=True).data)

    @action(detail=False, methods=["get"], url_path="pending-approval")
    def pending_approval(self, request):
        qs = self.filter_queryset(self.get_queryset()).filter(status="pending_approval")
        return ok(self.get_serializer(qs, many=True).data)

class TaxPermission(BasePermission):
    """Super Admin manages every branch's taxes. Sales reads the active taxes of its own branches."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if u.is_super_admin:
            return True
        return request.method in SAFE_METHODS and "sales" in u.access


class TaxViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Tax.objects.select_related("branch")
    serializer_class = TaxSerializer
    permission_classes = [TaxPermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["name"]
    filterset_fields = ["branch", "active"]

    def get_queryset(self):
        qs = super().get_queryset()
        return qs if self.request.user.is_super_admin else qs.filter(active=True)


class SalesOrderPermission(BasePermission):
    """Read only for everyone who may see it: orders are created by confirming a quotation."""
    def has_permission(self, request, view):
        u = request.user
        return u.is_authenticated and (u.is_super_admin or bool(u.access & {"sales", "finance", "project_manager"}))


class SalesOrderViewSet(ListTotalsMixin, BranchScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = SalesOrder.objects.select_related("client", "branch", "quote", "project", "finance_order") \
                                 .prefetch_related("lines").order_by("-created_at")
    serializer_class = SalesOrderSerializer
    permission_classes = [SalesOrderPermission]
    search_fields = ["order_number", "client__name", "quote__quote_number"]
    filterset_fields = ["status", "branch", "client", "quote__salesperson"]
    totals_fields = (("total", "currency"),)

    def get_queryset(self):
        qs = super().get_queryset()
        u = self.request.user
        return qs if sees_whole_branch(u) else qs.filter(own_quotes(u, "quote__"))
