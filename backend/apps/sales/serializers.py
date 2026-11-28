import datetime
from decimal import Decimal
from rest_framework import serializers
from apps.crm.serializers import PHONE_RE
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


class NewCustomerSerializer(serializers.Serializer):
    """A customer typed into the quotation form; created with the quotation, in the same transaction."""
    name = serializers.CharField(max_length=200, error_messages={"blank": "Enter the customer's name.",
                                                                  "required": "Enter the customer's name."})
    email = serializers.EmailField(error_messages={"blank": "Enter the customer's email.", "required": "Enter the customer's email.",
                                                    "invalid": "Enter a valid email address, for example name@company.com."})
    phone = serializers.CharField(max_length=30, error_messages={"blank": "Enter the customer's phone.",
                                                                  "required": "Enter the customer's phone."})

    def validate_name(self, v):
        if not v.strip():
            raise serializers.ValidationError("Enter the customer's name.")
        return v.strip()

    def validate_phone(self, v):
        v = v.strip()
        if not PHONE_RE.match(v):
            raise serializers.ValidationError("Enter a valid phone number: digits, spaces, dashes and an optional leading +.")
        return v


def duplicate_customer_error(branch, name, email):
    """None, or the errors for a customer that already exists (offering it when it is in the same branch)."""
    from apps.crm.models import Client
    same = Client.objects.filter(branch=branch)
    existing = same.filter(email__iexact=email).first()
    field = "email"
    if existing is None:
        existing, field = same.filter(name__iexact=name).first(), "name"
    if existing is not None:
        what = "email" if field == "email" else "name"
        return {"new_customer": {field: [f"A customer with this {what} already exists: {existing.name} ({existing.email}). "
                                         "Use the existing customer instead."]},
                "existing_customer": {"id": str(existing.id), "name": existing.name, "email": existing.email}}
    if Client.objects.filter(email__iexact=email).exists():
        return {"new_customer": {"email": ["This email is already used by a customer of another branch."]}}
    return None


class QuoteSerializer(BranchValidationMixin, serializers.ModelSerializer):
    items = QuoteItemSerializer(many=True)
    new_customer = NewCustomerSerializer(write_only=True, required=False)
    client_name = serializers.CharField(source="client.name", read_only=True)
    lead_name = serializers.CharField(source="lead.name", read_only=True)
    opportunity_name = serializers.CharField(source="opportunity.name", read_only=True, default=None)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    salesperson_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    sales_order = serializers.SerializerMethodField()

    class Meta:
        model = Quote
        fields = ["id", "quote_number", "client", "client_name", "lead", "lead_name", "opportunity",
                  "opportunity_name", "new_customer", "customer_name", "customer_email", "branch", "currency", "items",
                  "subtotal", "discount", "tax_rate", "tax", "total", "status", "status_label", "valid_until",
                  "payment_terms", "notes", "revision", "confirmed_at", "converted_project", "sales_order",
                  "created_by", "created_by_name", "salesperson", "salesperson_name", "created_at", "updated_at"]
        read_only_fields = ["id", "quote_number", "subtotal", "tax", "total", "status", "revision",
                            "confirmed_at", "converted_project", "created_by", "salesperson", "created_at", "updated_at"]
        extra_kwargs = {"valid_until": {"error_messages": {"required": "Enter the expiration date."}}}

    def get_salesperson_name(self, obj):
        u = obj.salesperson
        return (f"{u.first_name} {u.last_name}".strip() or u.username) if u else None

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
        new = attrs.get("new_customer")
        if new is not None:
            if self.instance is not None:
                raise serializers.ValidationError({"new_customer": ["A new customer can only be added to a new quotation."]})
            if client is not None or lead is not None:
                raise serializers.ValidationError({"client": ["Choose an existing customer or create a new one, not both."]})
            if opp is not None:
                raise serializers.ValidationError({"opportunity": ["An opportunity already has its customer."]})
            dup = duplicate_customer_error(branch, new["name"], new["email"])
            if dup:
                raise serializers.ValidationError(dup)
            client = True                                    # created by the service, inside the transaction
        user = self.context["request"].user
        if opp is not None and not (user.is_super_admin or "sales_manager" in user.role_codes) and opp.owner_id != user.id:
            raise serializers.ValidationError({"opportunity": ["You can only quote your own opportunities."]})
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
            if obj and obj is not True and branch and obj.branch_id != branch.id:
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
