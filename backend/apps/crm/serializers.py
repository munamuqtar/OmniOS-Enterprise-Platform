import re
from django.utils import timezone
from rest_framework import serializers
from apps.branches.models import Branch
from apps.core.serializers import BranchValidationMixin
from .models import Client, Lead, LeadActivity, LeadStatusHistory
from .models import Activity, Opportunity, OpportunityStageHistory

class ClientSerializer(BranchValidationMixin, serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = Client
        fields = "__all__"
        read_only_fields = ["id", "created_by", "created_at", "updated_at"]

    def validate_email(self, value):
        qs = Client.objects.filter(email__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("A client with this email already exists.")
        return value

class LeadSerializer(BranchValidationMixin, serializers.ModelSerializer):
    owner_name = serializers.CharField(source="owner.username", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = Lead
        fields = "__all__"
        read_only_fields = ["id", "status", "unqualified_reason", "converted_client",
                            "business_requirement", "budget", "customer_interest",
                            "expected_timeline", "created_by", "created_at", "updated_at"]

    def validate_owner(self, owner):
        branch = self.initial_data.get("branch") or getattr(self.instance, "branch_id", None)
        if owner and branch and not owner.is_super_admin and str(branch) not in map(str, owner.branch_ids()):
            raise serializers.ValidationError("Assigned salesperson has no access to this branch.")
        return owner

    def validate(self, attrs):
        if self.instance and self.instance.status == "converted":
            raise serializers.ValidationError("Converted leads cannot be edited.")
        return attrs

class QualifySerializer(serializers.Serializer):
    business_requirement = serializers.CharField()
    budget = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=0)
    customer_interest = serializers.CharField()
    expected_timeline = serializers.CharField()
    notes = serializers.CharField(required=False, allow_blank=True)

class UnqualifySerializer(serializers.Serializer):
    reason = serializers.CharField()

class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["contacted", "pending"])   # follow-up states only
    reason = serializers.CharField(required=False, allow_blank=True, default="")

class ConvertSerializer(serializers.Serializer):
    address = serializers.CharField(required=False, allow_blank=True, default="")
    contact_person = serializers.CharField(required=False, allow_blank=True, default="")

class ActivitySerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = LeadActivity
        fields = ["id", "kind", "description", "activity_date", "next_follow_up",
                  "created_by_name", "created_at"]
        read_only_fields = ["id", "created_by_name", "created_at"]

class HistorySerializer(serializers.ModelSerializer):
    class Meta:
        model = LeadStatusHistory
        fields = ["from_status", "to_status", "reason", "changed_by", "created_at"]




PHONE_RE = re.compile(r"^\+?[0-9][0-9 ()\-]{5,24}$")


class OpportunitySerializer(BranchValidationMixin, serializers.ModelSerializer):
    contact_name = serializers.CharField(max_length=200, error_messages={
        "blank": "Enter the contact name.", "required": "Enter the contact name."})
    contact_email = serializers.EmailField(error_messages={
        "blank": "Enter the contact email.", "required": "Enter the contact email.",
        "invalid": "Enter a valid email address, for example name@company.com."})
    contact_phone = serializers.CharField(max_length=30, error_messages={
        "blank": "Enter the contact phone.", "required": "Enter the contact phone."})
    expected_revenue = serializers.DecimalField(max_digits=14, decimal_places=2, error_messages={
        "required": "Enter the expected revenue.", "invalid": "Enter a number, for example 2500."})
    branch = serializers.PrimaryKeyRelatedField(queryset=Branch.objects.all(), required=False)
    priority = serializers.IntegerField(required=False, min_value=0, max_value=5, error_messages={
        "min_value": "The rating must be between 0 and 5 stars.", "max_value": "The rating must be between 0 and 5 stars.",
        "invalid": "The rating must be a whole number from 0 to 5."})
    client_name = serializers.CharField(source="client.name", read_only=True)
    lead_name = serializers.CharField(source="lead.name", read_only=True)
    owner_name = serializers.SerializerMethodField()
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    quote_count = serializers.SerializerMethodField()
    next_activity = serializers.SerializerMethodField()

    class Meta:
        model = Opportunity
        fields = "__all__"
        read_only_fields = ["id", "stage", "probability", "lost_reason", "approved_at",
                            "created_by", "created_at", "updated_at"]

    def get_owner_name(self, obj):
        o = obj.owner
        return (f"{o.first_name} {o.last_name}".strip() or o.username) if o else None

    def get_next_activity(self, obj):
        """The next planned activity (earliest due date first), for the kanban card."""
        planned = getattr(obj, "planned_activities", None)
        act = planned[0] if planned is not None and planned else (
            None if planned is not None else obj.activities.filter(status="planned").first())
        if act is None:
            return None
        return {"id": act.id, "type": act.type, "summary": act.summary, "due_date": act.due_date,
                "overdue": bool(act.due_date and act.due_date < timezone.localdate())}

    def get_quote_count(self, obj):
        return getattr(obj, "n_quotes", None) if hasattr(obj, "n_quotes") else obj.quotes.count()

    def validate_contact_name(self, v):
        if not v.strip():
            raise serializers.ValidationError("Enter the contact name.")
        return v.strip()

    def validate_contact_phone(self, v):
        v = v.strip()
        if not v:
            raise serializers.ValidationError("Enter the contact phone.")
        if not PHONE_RE.match(v):
            raise serializers.ValidationError("Enter a valid phone number: digits, spaces, dashes and an optional leading +.")
        return v

    def validate_expected_revenue(self, v):
        if v <= 0:
            raise serializers.ValidationError("Expected revenue must be greater than 0.")
        return v

    def validate_probability(self, p):
        if not 0 <= p <= 100:
            raise serializers.ValidationError("Probability must be between 0 and 100.")
        return p

    def validate(self, attrs):
        user = self.context["request"].user
        if "branch" not in attrs and not self.instance:
            ids = user.branch_ids()
            if len(ids) != 1:
                raise serializers.ValidationError({"branch": ["Select a branch."]})
            attrs["branch"] = Branch.objects.get(pk=ids[0])     # defaults to the user's branch
        branch = attrs.get("branch", getattr(self.instance, "branch", None))
        lead = attrs.get("lead", getattr(self.instance, "lead", None))
        client = attrs.get("client", getattr(self.instance, "client", None))
        for obj, field in ((lead, "lead"), (client, "client")):
            if obj and obj.branch_id != branch.id:
                raise serializers.ValidationError({field: ["Must belong to the same branch as the opportunity."]})
        owner = attrs.get("owner")
        if owner is not None and owner.pk != user.pk and not (user.is_super_admin or "sales_manager" in user.role_codes):
            raise serializers.ValidationError({"owner": ["Only the Sales Manager can give an opportunity to someone else."]})
        if owner is not None:
            if "sales" not in owner.access:
                raise serializers.ValidationError({"owner": ["The owner must be a Sales user."]})
            if branch.id not in owner.branch_ids():
                raise serializers.ValidationError({"owner": ["The owner has no access to this branch."]})
        if self.instance:
            if self.instance.stage == "lost":
                raise serializers.ValidationError("Lost opportunities cannot be edited.")
            if self.instance.stage == "approved" and "branch" in attrs and attrs["branch"].id != self.instance.branch_id:
                raise serializers.ValidationError({"branch": ["An approved opportunity cannot move to another branch."]})
        return attrs


class OppStageSerializer(serializers.Serializer):
    stage = serializers.ChoiceField(choices=Opportunity.Stage.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class OppHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = OpportunityStageHistory
        fields = ["from_stage", "to_stage", "reason", "changed_by", "changed_by_name", "created_at"]



class ActivitySerializer(serializers.ModelSerializer):
    summary = serializers.CharField(max_length=255, error_messages={
        "blank": "Describe the activity.", "required": "Describe the activity."})
    type_label = serializers.CharField(source="get_type_display", read_only=True)
    assigned_to_name = serializers.SerializerMethodField()
    created_by_name = serializers.CharField(source="created_by.username", read_only=True, default=None)
    overdue = serializers.SerializerMethodField()
    opportunity_name = serializers.CharField(source="opportunity.name", read_only=True)

    class Meta:
        model = Activity
        fields = ["id", "opportunity", "opportunity_name", "type", "type_label", "summary", "due_date", "status", "assigned_to",
                  "assigned_to_name", "created_by", "created_by_name", "done_at", "overdue", "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_by", "done_at", "created_at", "updated_at"]

    def get_assigned_to_name(self, obj):
        u = obj.assigned_to
        return (f"{u.first_name} {u.last_name}".strip() or u.username) if u else None

    def get_overdue(self, obj):
        return obj.status == "planned" and bool(obj.due_date and obj.due_date < timezone.localdate())

    def validate_opportunity(self, opp):
        user = self.context["request"].user
        if not user.is_super_admin and opp.branch_id not in user.branch_ids():
            raise serializers.ValidationError("You do not have access to this opportunity's branch.")
        return opp

    def validate_due_date(self, v):
        if v is not None and v < timezone.localdate():
            raise serializers.ValidationError("The due date cannot be in the past.")
        return v
