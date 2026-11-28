import datetime
from decimal import Decimal
from rest_framework import serializers
from apps.core.serializers import BranchValidationMixin
from apps.accounts.models import User
from .models import Quote, QuoteItem, QuoteApproval, SalesOrder, SalesOrderLine, Tax


class TaxSerializer(BranchValidationMixin, serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = Tax
        fields = ["id", "name", "rate", "branch", "branch_name", "active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []                                   # the unique check below gives a field error

    def validate_name(self, v):
        if not v.strip():
            raise serializers.ValidationError("Enter a tax name.")
        return v.strip()

    def validate_rate(self, v):
        if not Decimal("0") <= v <= Decimal("100"):
            raise serializers.ValidationError("Rate must be between 0 and 100.")
        return v

    def validate(self, attrs):
        name = attrs.get("name", getattr(self.instance, "name", None))
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        qs = Tax.objects.filter(branch=branch, name__iexact=name)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError({"name": ["This branch already has a tax with this name."]})
        return attrs


class QuoteItemSerializer(serializers.ModelSerializer):
    tax = serializers.PrimaryKeyRelatedField(queryset=Tax.objects.all(), required=False, allow_null=True)

    class Meta:
        model = QuoteItem
        fields = ["id", "description", "quantity", "unit", "unit_price", "tax", "tax_name", "tax_rate",
                  "tax_amount", "line_total"]
        read_only_fields = ["id", "tax_name", "tax_rate", "tax_amount", "line_total"]

    def validate_description(self, v):
        if not v.strip():
            raise serializers.ValidationError("Describe the line.")
        return v.strip()

    def validate_quantity(self, v):
        if v <= 0:
            raise serializers.ValidationError("Quantity must be greater than zero.")
        return v

    def validate_unit_price(self, v):
        if v < 0:
            raise serializers.ValidationError("Unit price cannot be negative.")
        return v


class QuoteSerializer(BranchValidationMixin, serializers.ModelSerializer):
    items = QuoteItemSerializer(many=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    lead_name = serializers.CharField(source="lead.name", read_only=True)
    opportunity_name = serializers.CharField(source="opportunity.name", read_only=True, default=None)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    sales_order = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = ["id", "quote_number", "client", "client_name", "lead", "lead_name", "opportunity",
                  "opportunity_name", "customer_name", "customer_email", "branch", "currency", "items",
                  "subtotal", "discount", "tax_rate", "tax", "total", "status", "status_label", "valid_until",
                  "payment_terms", "notes", "revision", "confirmed_at", "converted_project", "sales_order",
                  "created_by", "created_by_name", "created_at", "updated_at"]
        read_only_fields = ["id", "quote_number", "subtotal", "tax", "total", "status", "revision",
                            "confirmed_at", "converted_project", "created_by", "created_at", "updated_at"]
        extra_kwargs = {"valid_until": {"error_messages": {"required": "Enter the expiration date."}}}

    def get_sales_order(self, obj):
        order = getattr(obj, "sales_order", None)
        return {"id": order.id, "order_number": order.order_number, "status": order.status} if order else None

    def validate_items(self, items):
        if not items:
            raise serializers.ValidationError("At least one item is required.")
        return items

    def validate_valid_until(self, v):
        if v < datetime.date.today():
            raise serializers.ValidationError("The expiration date must be today or later.")
        return v

    def validate_discount(self, v):
        if v < 0:
            raise serializers.ValidationError("Discount cannot be negative.")
        return v

    def validate_tax_rate(self, v):
        if not Decimal("0") <= v <= Decimal("100"):
            raise serializers.ValidationError("Tax rate must be between 0 and 100.")
        return v

    def validate(self, attrs):
        client = attrs.get("client", getattr(self.instance, "client", None))
        lead = attrs.get("lead", getattr(self.instance, "lead", None))
        opp = attrs.get("opportunity", getattr(self.instance, "opportunity", None))
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        if opp is not None:
            if opp.branch_id != branch.id:
                raise serializers.ValidationError({"opportunity": ["The opportunity belongs to another branch."]})
            if opp.stage != "approved":
                raise serializers.ValidationError({"opportunity": ["Only approved opportunities can be quoted."]})
            if client is None:
                client = attrs["client"] = opp.client
            elif opp.client_id != client.id:
                raise serializers.ValidationError({"opportunity": ["The opportunity belongs to another customer."]})
        if not client and not lead:
            raise serializers.ValidationError({"client": ["Select a customer."]})
        for obj, field in ((client, "client"), (lead, "lead")):
            if obj and branch and obj.branch_id != branch.id:
                raise serializers.ValidationError({field: ["Must belong to the same branch as the quotation."]})
        errors = []
        for item in attrs.get("items") or []:
            tax = item.get("tax")
            if tax is not None and (tax.branch_id != branch.id or not tax.active):
                errors.append({"tax": ["Pick an active tax of this branch."]})
            else:
                errors.append({})
        if any(errors):
            raise serializers.ValidationError({"items": errors})
        return attrs


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField()


class ApprovalSerializer(serializers.ModelSerializer):
    actor_name = serializers.CharField(source="actor.username", read_only=True)

    class Meta:
        model = QuoteApproval
        fields = ["revision", "decision", "actor_name", "reason", "created_at"]


class ConvertQuoteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=200)
    manager = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    description = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": ["End date cannot be before the start date."]})
        return attrs


class SalesOrderLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = SalesOrderLine
        fields = ["id", "description", "quantity", "unit", "unit_price", "tax_name", "tax_rate", "tax_amount",
                  "line_total"]
        read_only_fields = fields


class SalesOrderSerializer(serializers.ModelSerializer):
    lines = SalesOrderLineSerializer(many=True, read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    quote_number = serializers.CharField(source="quote.quote_number", read_only=True)
    project_code = serializers.CharField(source="project.project_code", read_only=True, default=None)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)
    finance_order = serializers.SerializerMethodField()

    class Meta:
        model = SalesOrder
        fields = ["id", "order_number", "quote", "quote_number", "client", "client_name", "branch", "branch_name",
                  "order_date", "currency", "subtotal", "discount", "tax", "total", "status", "project",
                  "project_code", "project_name", "finance_order", "lines", "created_at"]
        read_only_fields = fields

    def get_finance_order(self, obj):
        fo = getattr(obj, "finance_order", None)
        return {"id": fo.id, "number": fo.number, "status": fo.status} if fo else None
