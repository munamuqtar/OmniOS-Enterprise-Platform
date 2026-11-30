import datetime
from decimal import Decimal
from rest_framework import serializers
from .models import BankAccount, FinanceOrder, Invoice, InvoiceItem, InvoiceStatusHistory, Payment
from .services import payment_status

class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = ["id", "description", "quantity", "unit", "unit_price", "tax_name", "tax_rate", "tax_amount",
                  "line_total"]
        read_only_fields = fields

class InvoiceSerializer(serializers.ModelSerializer):
    items = InvoiceItemSerializer(many=True, read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True)
    project_code = serializers.CharField(source="project.project_code", read_only=True)
    timesheet_ids = serializers.ListField(child=serializers.UUIDField(), write_only=True,
                                          required=False, allow_empty=False)
    hourly_rate = serializers.DecimalField(max_digits=10, decimal_places=2, write_only=True,
                                           required=False, min_value=Decimal("0.01"))
    order_number = serializers.CharField(source="order.number", read_only=True, default=None)
    payment_status = serializers.SerializerMethodField()

    class Meta:
        model = Invoice
        fields = ["id", "invoice_number", "client", "client_name", "branch", "project", "project_name",
                  "project_code", "issue_date", "due_date", "currency", "items", "subtotal", "discount",
                  "tax_rate", "tax", "total", "amount_paid", "balance", "status", "cancel_reason",
                  "notes", "invoice_source", "order", "order_number", "timesheet_ids", "hourly_rate",
                  "payment_status", "created_at", "updated_at"]
        read_only_fields = ["id", "invoice_number", "client", "branch", "subtotal", "tax", "total",
                            "amount_paid", "balance", "status", "cancel_reason", "invoice_source", "order",
                            "created_at", "updated_at"]

    def get_payment_status(self, obj):
        return payment_status(obj)

    def validate_discount(self, v):
        if v < 0:
            raise serializers.ValidationError("Discount cannot be negative.")
        return v

    def validate_tax_rate(self, v):
        if not Decimal("0") <= v <= Decimal("100"):
            raise serializers.ValidationError("Tax rate must be between 0 and 100.")
        return v

    def validate(self, attrs):
        user = self.context["request"].user
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        project = get("project")
        if not user.is_super_admin and project.branch_id not in user.branch_ids():
            raise serializers.ValidationError({"project": ["You do not have access to this project's branch."]})
        if self.instance:
            if self.instance.status != "draft":
                raise serializers.ValidationError("Only draft invoices can be edited.")
            if project.id != self.instance.project_id:
                raise serializers.ValidationError({"project": ["The project cannot be changed."]})
            if ("timesheet_ids" in attrs) != ("hourly_rate" in attrs):
                raise serializers.ValidationError("Send timesheet_ids and hourly_rate together to change the billed work.")
        else:
            if not attrs.get("timesheet_ids"):
                raise serializers.ValidationError({"timesheet_ids": ["Select approved timesheets to bill."]})
            if "hourly_rate" not in attrs:
                raise serializers.ValidationError({"hourly_rate": ["Hourly rate is required."]})
        issue = get("issue_date") or datetime.date.today()
        if get("due_date") < issue:
            raise serializers.ValidationError({"due_date": ["Due date cannot be before the issue date."]})
        return attrs

class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField()

class InvoiceHistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceStatusHistory
        fields = ["from_status", "to_status", "reason", "changed_by", "created_at"]

class PaymentSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True)
    client_name = serializers.CharField(source="client.name", read_only=True)
    initial_status = serializers.ChoiceField(choices=["pending", "confirmed"], default="confirmed", write_only=True)
    currency = serializers.CharField(source="invoice.currency", read_only=True)
    bank_account = serializers.PrimaryKeyRelatedField(
        queryset=BankAccount.objects.all(), error_messages={
            "required": "Choose the bank account that received the money.",
            "null": "Choose the bank account that received the money.",
            "does_not_exist": "This bank account does not exist."})
    bank_account_name = serializers.CharField(source="bank_account.name", read_only=True)

    class Meta:
        model = Payment
        fields = ["id", "payment_number", "invoice", "invoice_number", "client", "client_name", "amount",
                  "currency", "method", "reference", "payment_date", "status", "notes", "reject_reason",
                  "recorded_by", "reconciled_by", "reconciled_at", "initial_status", "bank_account",
                  "bank_account_name", "created_at"]
        read_only_fields = ["id", "payment_number", "client", "status", "reject_reason", "recorded_by",
                            "reconciled_by", "reconciled_at", "created_at"]

    def validate_amount(self, v):
        if v <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return v

    def validate_reference(self, v):
        return (v or "").strip()                     # optional

    def validate_payment_date(self, v):
        if v > datetime.date.today():
            raise serializers.ValidationError("Payment date cannot be in the future.")
        return v

    def validate_invoice(self, inv):
        user = self.context["request"].user
        if not user.is_super_admin and inv.branch_id not in user.branch_ids():
            raise serializers.ValidationError("You do not have access to this invoice's branch.")
        return inv

    def validate_bank_account(self, bank):
        user = self.context["request"].user
        if not user.is_super_admin and bank.branch_id not in user.branch_ids():
            raise serializers.ValidationError("The bank account must belong to the invoice's branch.")
        return bank


class RegisterPaymentSerializer(serializers.Serializer):
    """The "Register payment" dialog. The bank account is required (accounts exist); the service checks it."""
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, error_messages={
        "required": "Enter the amount.", "invalid": "Enter an amount."})
    payment_date = serializers.DateField(required=False)
    method = serializers.ChoiceField(choices=Payment.Method.choices, error_messages={"invalid_choice": "Pick a payment method."})
    reference = serializers.CharField(required=False, allow_blank=True, default="", max_length=100)
    notes = serializers.CharField(required=False, allow_blank=True, default="")
    bank_account = serializers.PrimaryKeyRelatedField(queryset=BankAccount.objects.all(), error_messages={
        "required": "Choose the bank account that received the money.", "null": "Choose the bank account that received the money.",
        "does_not_exist": "This bank account does not exist."})
    idempotency_key = serializers.CharField(required=False, allow_blank=True, max_length=64)

    def validate_amount(self, v):
        if v <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return v

    def validate_payment_date(self, v):
        if v > datetime.date.today():
            raise serializers.ValidationError("Payment date cannot be in the future.")
        return v


class BankAccountSerializer(serializers.ModelSerializer):
    """Balances are computed (services.with_balance), never written."""
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    received = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)
    balance = serializers.DecimalField(max_digits=16, decimal_places=2, read_only=True)

    class Meta:
        model = BankAccount
        fields = ["id", "name", "account_number", "currency", "branch", "branch_name", "opening_balance", "received",
                  "balance", "active", "created_at", "updated_at"]
        read_only_fields = ["id", "created_at", "updated_at"]
        validators = []                              # the (branch, name) check below gives a field error instead

    def validate_name(self, v):
        if not v.strip():
            raise serializers.ValidationError("Enter the account name.")
        return v.strip()

    def validate_currency(self, v):
        v = v.strip().upper()
        if len(v) != 3 or not v.isalpha():
            raise serializers.ValidationError("Use a three-letter currency code, for example USD.")
        return v

    def validate_opening_balance(self, v):
        if v < 0:
            raise serializers.ValidationError("The opening balance cannot be negative.")
        return v

    def validate(self, attrs):
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        branch, name = get("branch"), get("name")
        clash = BankAccount.objects.filter(branch=branch, name__iexact=name)
        if self.instance:
            clash = clash.exclude(pk=self.instance.pk)
        if clash.exists():
            raise serializers.ValidationError({"name": [f"{branch.name} already has an account named \"{name}\"."]})
        if self.instance and self.instance.payments.exists():
            for field in ("branch", "currency"):
                if field in attrs and attrs[field] != getattr(self.instance, field):
                    raise serializers.ValidationError({field: [
                        "This account already received payments, so its branch and currency cannot change."]})
        return attrs


class BankOptionSerializer(serializers.ModelSerializer):
    """The bank selector in the payment form: no balances."""
    class Meta:
        model = BankAccount
        fields = ["id", "name"]

class OrderLineSerializer(serializers.Serializer):
    description = serializers.CharField()
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2)
    unit = serializers.CharField()
    unit_price = serializers.DecimalField(max_digits=14, decimal_places=2)
    tax_name = serializers.CharField()
    tax_rate = serializers.DecimalField(max_digits=5, decimal_places=2)
    tax_amount = serializers.DecimalField(max_digits=14, decimal_places=2)
    line_total = serializers.DecimalField(max_digits=14, decimal_places=2)

class FinanceOrderSerializer(serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    project_code = serializers.CharField(source="project.project_code", read_only=True)
    project_name = serializers.CharField(source="project.name", read_only=True)
    sales_order_number = serializers.CharField(source="sales_order.order_number", read_only=True)
    quote = serializers.UUIDField(source="sales_order.quote_id", read_only=True)
    quote_number = serializers.CharField(source="sales_order.quote.quote_number", read_only=True)
    lines = OrderLineSerializer(source="sales_order.lines", many=True, read_only=True)
    invoice = serializers.SerializerMethodField()

    class Meta:
        model = FinanceOrder
        fields = ["id", "number", "sales_order", "sales_order_number", "quote", "quote_number", "client",
                  "client_name", "branch", "branch_name", "project", "project_code", "project_name", "currency",
                  "subtotal", "discount", "tax", "total", "status", "lines", "invoice", "created_at"]
        read_only_fields = fields

    def get_invoice(self, obj):
        inv = obj.invoices.exclude(status="cancelled").order_by("-created_at").first()
        return {"id": inv.id, "invoice_number": inv.invoice_number, "status": inv.status} if inv else None

class InvoiceFromOrderSerializer(serializers.Serializer):
    due_date = serializers.DateField(required=False)
    issue_date = serializers.DateField(required=False)
    notes = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        issue = attrs.get("issue_date") or datetime.date.today()
        attrs.setdefault("due_date", issue + datetime.timedelta(days=30))
        if attrs["due_date"] < issue:
            raise serializers.ValidationError({"due_date": ["Due date cannot be before the issue date."]})
        return attrs
