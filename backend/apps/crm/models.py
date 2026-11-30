from django.core.validators import MaxValueValidator
from django.db import models
from apps.organizations.models import TimeStampedModel
from apps.branches.models import Branch

class Client(TimeStampedModel):
    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"

    name = models.CharField(max_length=200)
    company_name = models.CharField(max_length=200, blank=True)
    contact_person = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="clients")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"]), models.Index(fields=["email"])]

    def __str__(self):
        return self.name

class Lead(TimeStampedModel):
    class Status(models.TextChoices):
        NEW = "new", "New"
        CONTACTED = "contacted", "Contacted"
        PENDING = "pending", "Pending"
        QUALIFIED = "qualified", "Qualified"
        UNQUALIFIED = "unqualified", "Unqualified"
        CONVERTED = "converted", "Converted"

    name = models.CharField(max_length=200)
    company_name = models.CharField(max_length=200, blank=True)
    email = models.EmailField()
    phone = models.CharField(max_length=30, blank=True)
    source = models.CharField(max_length=100, blank=True)
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="leads")
    owner = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="leads")
    notes = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.NEW)

    # qualification info
    business_requirement = models.TextField(blank=True)
    budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    customer_interest = models.CharField(max_length=200, blank=True)
    expected_timeline = models.CharField(max_length=200, blank=True)
    unqualified_reason = models.TextField(blank=True)

    converted_client = models.OneToOneField(Client, null=True, blank=True,
                                            on_delete=models.SET_NULL, related_name="source_lead")
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"]), models.Index(fields=["owner"])]

    def __str__(self):
        return self.name

class LeadStatusHistory(TimeStampedModel):
    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="history")
    from_status = models.CharField(max_length=12)
    to_status = models.CharField(max_length=12)
    changed_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)

class LeadActivity(TimeStampedModel):
    class Kind(models.TextChoices):
        CALL = "call", "Call"
        EMAIL = "email", "Email"
        MEETING = "meeting", "Meeting"
        NOTE = "note", "Note"
        FOLLOW_UP = "follow_up", "Follow Up"

    lead = models.ForeignKey(Lead, on_delete=models.CASCADE, related_name="activities")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    description = models.TextField()
    activity_date = models.DateTimeField()
    next_follow_up = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

class Opportunity(TimeStampedModel):
    class Stage(models.TextChoices):
        NEW = "new", "New"
        QUALIFIED = "qualified", "Qualified"
        PROPOSITION = "proposition", "Proposition"
        APPROVED = "approved", "Approved"
        LOST = "lost", "Lost"

    name = models.CharField(max_length=200)
    contact_name = models.CharField(max_length=200, blank=True)
    contact_email = models.EmailField(blank=True)
    contact_phone = models.CharField(max_length=30, blank=True)
    lead = models.ForeignKey(Lead, null=True, blank=True, on_delete=models.PROTECT, related_name="opportunities")
    client = models.ForeignKey(Client, null=True, blank=True, on_delete=models.PROTECT, related_name="opportunities")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="opportunities")
    owner = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="opportunities")
    expected_revenue = models.DecimalField(max_digits=14, decimal_places=2)
    probability = models.PositiveSmallIntegerField(default=10)   # 0-100, set from the stage
    priority = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(5)])   # stars, 0 to 5
    expected_close_date = models.DateField(null=True, blank=True)
    stage = models.CharField(max_length=14, choices=Stage.choices, default=Stage.NEW)
    lost_reason = models.TextField(blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "stage"])]

    def __str__(self):
        return self.name

class OpportunityStageHistory(TimeStampedModel):
    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="history")
    from_stage = models.CharField(max_length=14)
    to_stage = models.CharField(max_length=14)
    changed_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    reason = models.TextField(blank=True)

class Activity(TimeStampedModel):
    """A scheduled follow-up on an opportunity (call, email, meeting or to-do)."""
    class Type(models.TextChoices):
        CALL = "call", "Call"
        EMAIL = "email", "Email"
        MEETING = "meeting", "Meeting"
        TODO = "todo", "To-do"

    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        DONE = "done", "Done"

    opportunity = models.ForeignKey(Opportunity, on_delete=models.CASCADE, related_name="activities")
    type = models.CharField(max_length=10, choices=Type.choices, default=Type.TODO)
    summary = models.CharField(max_length=255)
    due_at = models.DateTimeField(null=True, blank=True)         # date and time (stored in UTC)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PLANNED)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    assigned_to = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="opportunity_activities")
    done_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["status", models.F("due_at").asc(nulls_last=True), "created_at"]
        indexes = [models.Index(fields=["opportunity", "status"]), models.Index(fields=["assigned_to", "status", "due_at"])]
        verbose_name_plural = "activities"

    def __str__(self):
        return f"{self.get_type_display()}: {self.summary}"[:255]
