import datetime
from django.db import models
from django.utils import timezone
from apps.organizations.models import TimeStampedModel
from apps.branches.models import Branch

class Project(TimeStampedModel):
    class Status(models.TextChoices):
        TO_PLAN = "to_plan", "To plan"          # handed over from a quotation: the PM sets the planned dates first
        DRAFT = "draft", "Draft"
        PLANNED = "planned", "Planned"
        ACTIVE = "active", "Active"
        ON_HOLD = "on_hold", "On Hold"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    project_code = models.CharField(max_length=30, unique=True, editable=False)
    name = models.CharField(max_length=200)
    client = models.ForeignKey("crm.Client", on_delete=models.PROTECT, related_name="projects")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="projects")
    description = models.TextField(blank=True)
    start_date = models.DateField(null=True, blank=True)     # planned start: empty until the PM plans the project
    end_date = models.DateField(null=True, blank=True)       # planned end
    planning_notes = models.TextField(blank=True, default="", db_default="")
    budget = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    manager = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.PROTECT,
                                related_name="managed_projects")    # empty until a PM takes a hand-over
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["branch", "status"])]

    def __str__(self):
        return f"{self.project_code} - {self.name}"

class ProjectMember(TimeStampedModel):
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="members")
    employee = models.ForeignKey("hr.Employee", on_delete=models.PROTECT, related_name="project_memberships")
    role = models.CharField(max_length=100, blank=True)

    class Meta:
        unique_together = ("project", "employee")

class ProjectStage(TimeStampedModel):
    """A column of the project's board. The four default stages each stand for a task status ("To do" = todo, ...);
    moving a task into one changes its status. Stages a PM adds (status empty) leave the status as it is."""
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="stages")
    name = models.CharField(max_length=60)
    sequence = models.PositiveIntegerField(default=0)
    folded = models.BooleanField(default=False)
    status = models.CharField(max_length=12, blank=True, default="", db_default="")

    class Meta:
        ordering = ["sequence", "created_at"]
        constraints = [models.UniqueConstraint(fields=["project", "name"], name="uniq_stage_name_per_project")]

    def __str__(self):
        return self.name


class Task(TimeStampedModel):
    class Status(models.TextChoices):
        TODO = "todo", "To Do"
        IN_PROGRESS = "in_progress", "In Progress"
        REVIEW = "review", "Review"
        COMPLETED = "completed", "Completed"

    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        URGENT = "urgent", "Urgent"

    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="tasks")
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    assigned_employee = models.ForeignKey("hr.Employee", null=True, blank=True,
                                          on_delete=models.SET_NULL, related_name="tasks")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField()                     # the deadline's local date (kept for filters and reports)
    deadline = models.DateTimeField(null=True, blank=True)
    estimated_hours = models.DecimalField(max_digits=6, decimal_places=2, null=True, blank=True)
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.MEDIUM)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.TODO)
    stage = models.ForeignKey(ProjectStage, null=True, blank=True, on_delete=models.PROTECT, related_name="tasks")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.CASCADE, related_name="subtasks")  # one level
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        indexes = [models.Index(fields=["project", "status"]), models.Index(fields=["due_date"])]

    DEFAULT_DEADLINE_TIME = datetime.time(17, 0)

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        """The deadline (date and time) decides due_date; code that only gives a due date gets 17:00 local."""
        if self.deadline is not None:
            self.due_date = timezone.localtime(self.deadline).date()
        elif self.due_date is not None:
            self.deadline = timezone.make_aware(datetime.datetime.combine(self.due_date, self.DEFAULT_DEADLINE_TIME))
        if self.stage_id is None and self.parent_id is None and self.project_id:   # every top-level task is on the board
            self.stage = ProjectStage.objects.filter(project_id=self.project_id, status=self.status).order_by("sequence").first()
            if kwargs.get("update_fields") is not None and self.stage_id:
                kwargs["update_fields"] = list(set(kwargs["update_fields"]) | {"stage"})
        if kwargs.get("update_fields") is not None and "deadline" in kwargs["update_fields"]:
            kwargs["update_fields"] = list(set(kwargs["update_fields"]) | {"due_date"})
        super().save(*args, **kwargs)


class TaskStageHistory(TimeStampedModel):
    """Every move of a task between stages (and the status it implied)."""
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="stage_history")
    from_stage = models.CharField(max_length=60, blank=True)
    to_stage = models.CharField(max_length=60)
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    changed_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["created_at"]