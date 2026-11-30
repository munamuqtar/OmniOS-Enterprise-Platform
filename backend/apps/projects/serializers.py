import datetime
from django.utils import timezone
from rest_framework import serializers
from apps.core.serializers import BranchValidationMixin
from apps.accounts.models import User
from apps.hr.models import Employee
from .models import Project, ProjectMember, ProjectStage, Task, TaskStageHistory
from . import services

def _day(d):
    return d.strftime("%b %d, %Y").replace(" 0", " ")


class ProjectSerializer(BranchValidationMixin, serializers.ModelSerializer):
    client_name = serializers.CharField(source="client.name", read_only=True)
    manager_name = serializers.CharField(source="manager.username", read_only=True, default=None)
    sales_order = serializers.SerializerMethodField()
    task_count = serializers.SerializerMethodField()
    completed_count = serializers.SerializerMethodField()
    progress = serializers.SerializerMethodField()
    needs_planning = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = ["id", "project_code", "name", "client", "client_name", "branch", "description",
                  "start_date", "end_date", "planning_notes", "needs_planning", "budget", "manager", "manager_name", "status",
                  "task_count", "completed_count", "progress", "sales_order", "created_at", "updated_at"]
        read_only_fields = ["id", "project_code", "status", "created_at", "updated_at"]

    def get_sales_order(self, obj):
        order = getattr(obj, "sales_order", None)
        if order is None:
            return None
        fo = getattr(order, "finance_order", None)
        return {"id": order.id, "order_number": order.order_number, "quote": order.quote_id,
                "quote_number": order.quote.quote_number, "total": order.total, "currency": order.currency,
                "finance_order": fo.id if fo else None, "finance_status": fo.status if fo else None}

    def _counts(self, obj):
        if hasattr(obj, "task_count"):                      # annotated in the list queryset
            return obj.task_count, obj.completed_count
        qs = obj.tasks.all()
        return qs.count(), qs.filter(status="completed").count()

    def get_task_count(self, obj):
        return self._counts(obj)[0]

    def get_completed_count(self, obj):
        return self._counts(obj)[1]

    def get_progress(self, obj):
        total, done = self._counts(obj)
        return round(100 * done / total) if total else 0

    def get_needs_planning(self, obj):
        return not services.is_planned(obj) and obj.status not in services.CLOSED

    def validate_budget(self, v):
        if v is not None and v < 0:
            raise serializers.ValidationError("Budget cannot be negative.")
        return v

    def validate(self, attrs):
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        if self.instance and self.instance.status in services.CLOSED:
            raise serializers.ValidationError(f"A {self.instance.status} project cannot be edited.")
        start, end = get("start_date"), get("end_date")
        if self.instance is None:                       # a project created by hand is planned from the start
            missing = {f: [m] for f, m in (("start_date", "Enter the planned start date."),
                                           ("end_date", "Enter the planned end date.")) if not get(f)}
            if missing:
                raise serializers.ValidationError(missing)
        if start and end and end < start:
            raise serializers.ValidationError({"end_date": ["End date cannot be before the start date."]})
        if get("client").branch_id != get("branch").id:
            raise serializers.ValidationError({"client": ["Client belongs to a different branch."]})
        services.check_manager(get("manager"), get("branch"))
        return attrs

class MemberSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    employee_number = serializers.CharField(source="employee.employee_number", read_only=True)

    class Meta:
        model = ProjectMember
        fields = ["id", "employee", "employee_name", "employee_number", "role", "created_at"]

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"

class AddMemberSerializer(serializers.Serializer):
    employee = serializers.PrimaryKeyRelatedField(queryset=Employee.objects.all())
    role = serializers.CharField(required=False, allow_blank=True, default="")

class RemoveMemberSerializer(serializers.Serializer):
    employee = serializers.PrimaryKeyRelatedField(queryset=Employee.objects.all())

class PlanSerializer(serializers.Serializer):
    """Plan project: both dates are checked by services.plan_project (field errors together)."""
    start_date = serializers.DateField(required=False, allow_null=True)
    end_date = serializers.DateField(required=False, allow_null=True)
    manager = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True), required=False, allow_null=True)
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Project.Status.choices)

class ProjectStageSerializer(serializers.ModelSerializer):
    task_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = ProjectStage
        fields = ["id", "project", "name", "sequence", "folded", "status", "task_count", "created_at"]
        read_only_fields = ["id", "sequence", "status", "task_count", "created_at"]


class StageHistorySerializer(serializers.ModelSerializer):
    changed_by_name = serializers.CharField(source="changed_by.username", read_only=True, default=None)

    class Meta:
        model = TaskStageHistory
        fields = ["from_stage", "to_stage", "from_status", "to_status", "changed_by_name", "created_at"]


class TaskSerializer(serializers.ModelSerializer):
    """deadline (date and time) is required; due_date is its local date (still accepted alone, as 17:00).
    The deadline may not be before the project's planned start, nor after its planned end unless the PM sends
    confirm_after_end. The assignee is an active Project-department employee of the project's branch; they join
    the project team automatically."""
    project_name = serializers.CharField(source="project.name", read_only=True)
    project_branch = serializers.UUIDField(source="project.branch_id", read_only=True)
    stage_name = serializers.CharField(source="stage.name", read_only=True, default=None)
    assignee_user = serializers.UUIDField(source="assigned_employee.user_id", read_only=True, default=None)
    assignee_name = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()
    logged_hours = serializers.SerializerMethodField()
    due_date = serializers.DateField(required=False, allow_null=True)
    deadline = serializers.DateTimeField(required=False, allow_null=False)
    confirm_after_end = serializers.BooleanField(write_only=True, required=False, default=False)
    parent = serializers.PrimaryKeyRelatedField(queryset=Task.objects.all(), required=False, allow_null=True)
    parent_title = serializers.CharField(source="parent.title", read_only=True, default=None)
    subtasks_total = serializers.SerializerMethodField()
    subtasks_done = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = ["id", "project", "project_name", "project_branch", "title", "description", "assigned_employee",
                  "assignee_name", "start_date", "due_date", "deadline", "estimated_hours", "logged_hours", "priority",
                  "status", "stage", "stage_name", "assignee_user", "is_overdue", "confirm_after_end",
                  "parent", "parent_title", "subtasks_total", "subtasks_done",
                  "created_at", "updated_at"]
        read_only_fields = ["id", "status", "created_at", "updated_at"]
        extra_kwargs = {"project": {"required": False}}          # a subtask takes its task's project

    def get_assignee_name(self, obj):
        e = obj.assigned_employee
        return f"{e.first_name} {e.last_name}" if e else None

    def get_is_overdue(self, obj):
        return services.is_overdue(obj)

    def get_logged_hours(self, obj):
        return services.logged_hours(obj)

    def _subtask_counts(self, obj):
        if hasattr(obj, "n_subtasks"):
            return obj.n_subtasks, obj.n_subtasks_done
        if obj.parent_id:
            return 0, 0
        return obj.subtasks.count(), obj.subtasks.filter(status="completed").count()

    def get_subtasks_total(self, obj):
        return self._subtask_counts(obj)[0]

    def get_subtasks_done(self, obj):
        return self._subtask_counts(obj)[1]

    def validate(self, attrs):
        def get(k):
            return attrs.get(k, getattr(self.instance, k, None))
        user = self.context["request"].user
        parent = attrs.get("parent") if self.instance is None else self.instance.parent
        if self.instance is not None and "parent" in attrs and attrs["parent"] != self.instance.parent:
            raise serializers.ValidationError({"parent": ["A task cannot change its parent."]})
        if parent is not None:                       # a subtask lives in its task's project, with no stage
            attrs.setdefault("project", parent.project)
            if attrs["project"].id != parent.project_id:
                raise serializers.ValidationError({"parent": ["The task belongs to another project."]})
            if self.instance is None:
                attrs.setdefault("start_date", parent.start_date)
                attrs.setdefault("assigned_employee", parent.assigned_employee)
            if attrs.get("stage") is not None:
                raise serializers.ValidationError({"stage": ["Subtasks have no stage."]})
        project = get("project")
        if project is None:
            raise serializers.ValidationError({"project": ["Pick the project."]})
        if self.instance and project.id != self.instance.project_id:
            raise serializers.ValidationError({"project": ["A task cannot be moved to another project."]})
        if not user.is_super_admin and project.branch_id not in user.branch_ids():
            raise serializers.ValidationError({"project": ["You do not have access to this project's branch."]})
        if project.status in services.CLOSED:
            raise serializers.ValidationError({"project": [f"Project is {project.status}."]})
        if not services.is_planned(project):
            raise serializers.ValidationError({"project": [f"Plan the project first. {services.NEEDS_DATES}"]})
        if "deadline" not in attrs and attrs.get("due_date"):            # older clients send only the date
            attrs["deadline"] = timezone.make_aware(datetime.datetime.combine(attrs["due_date"], Task.DEFAULT_DEADLINE_TIME))
        attrs.pop("due_date", None)                                       # always derived from the deadline
        errors = {}                                                       # dates and hours are reported together
        if self.instance is None:
            for f, msg in (("start_date", "Enter the planned start."), ("estimated_hours", "Enter the estimated hours."),
                           ("deadline", "Enter the deadline (date and time).")):
                if attrs.get(f) in (None, ""):
                    errors[f] = [msg]
        hours = attrs.get("estimated_hours")
        if hours is not None and hours <= 0:
            errors["estimated_hours"] = ["Estimated hours must be greater than 0."]
        start, deadline = get("start_date"), get("deadline")
        if start and project.start_date and start < project.start_date:
            errors["start_date"] = [f"The planned start cannot be before the project's planned start ({_day(project.start_date)})."]
        if deadline is not None and "deadline" in attrs:
            day = timezone.localtime(deadline).date()
            if start and day < start:
                errors["deadline"] = ["The deadline cannot be before the task's planned start."]
            elif day < project.start_date:
                errors["deadline"] = [f"The deadline cannot be before the project's planned start ({_day(project.start_date)})."]
            elif day > project.end_date and not attrs.get("confirm_after_end"):
                errors["deadline"] = [f"The deadline is after the project's planned end ({_day(project.end_date)}). "
                                      "Confirm to keep it."]
                errors["confirm_after_end"] = ["Tick to keep a deadline after the project's planned end."]
        if errors:
            raise serializers.ValidationError(errors)
        attrs.pop("confirm_after_end", None)
        if parent is not None:
            services.check_subtask(parent, attrs, self.instance)
        stage = attrs.get("stage")
        if stage is not None and stage.project_id != project.id:
            raise serializers.ValidationError({"stage": ["This stage belongs to another project."]})
        if self.instance is not None and "stage" in attrs and attrs["stage"] != self.instance.stage:
            raise serializers.ValidationError({"stage": ["Move the card on the board to change its stage."]})
        emp = get("assigned_employee")
        if emp and "assigned_employee" in attrs:
            services.check_project_employee(emp, project)
        return attrs
