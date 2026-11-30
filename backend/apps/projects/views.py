import datetime
import django_filters
from django.db.models import Count, Q
from rest_framework import viewsets
from rest_framework.decorators import action
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, SAFE_METHODS
from apps.core.filters import CurrentUserFilter
from apps.core.mixins import BranchScopedMixin
from apps.core.responses import ok
from apps.notifications import events
from .models import Project, ProjectStage, Task
from .serializers import (ProjectSerializer, MemberSerializer, AddMemberSerializer, RemoveMemberSerializer,
                          StatusSerializer, TaskSerializer, PlanSerializer, ProjectStageSerializer,
                          StageHistorySerializer)
from . import services

BROAD_READ = {"project_manager", "sales_manager", "finance"}

def is_manager(u):
    return u.is_super_admin or "project_manager" in u.role_codes

class ProjectPermission(BasePermission):
    """Super Admin and Project Manager: full. Sales, Finance, Employee: read only. HR: none."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if is_manager(u):
            return True
        return request.method in SAFE_METHODS and bool(u.role_codes & {"sales_manager", "finance", "employee"})

class ProjectFilter(django_filters.FilterSet):
    managed_by_me = CurrentUserFilter(field_name="manager", label="Only projects I manage")

    class Meta:
        model = Project
        fields = {"status": ["exact", "in"], "branch": ["exact"], "client": ["exact"], "manager": ["exact"]}


class ProjectViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Project.objects.select_related("client", "branch", "manager", "sales_order__quote",
                                              "sales_order__finance_order").annotate(
        task_count=Count("tasks", distinct=True),
        completed_count=Count("tasks", filter=Q(tasks__status="completed"), distinct=True),
    ).order_by("-created_at")
    serializer_class = ProjectSerializer
    permission_classes = [ProjectPermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["name", "project_code", "client__name"]
    filterset_class = ProjectFilter

    def get_queryset(self):
        qs = super().get_queryset()                     # branch isolation first
        u = self.request.user
        if u.is_super_admin or (u.role_codes & BROAD_READ):
            return qs
        return qs.filter(members__employee__user=u)     # Employee: assigned projects only

    def perform_create(self, serializer):
        project = serializer.save(project_code=services.next_project_code(), created_by=self.request.user)
        events.project_manager_assigned(project, self.request.user)

    def perform_update(self, serializer):
        old_manager = serializer.instance.manager_id
        project = serializer.save()
        if project.manager_id != old_manager:
            events.project_manager_assigned(project, self.request.user)

 

    @action(detail=False, methods=["get"])
    def handovers(self, request):
        """Projects created from confirmed quotations. ?unassigned=1 shows the ones waiting for a PM."""
        if not is_manager(request.user):
            raise PermissionDenied("Only project managers see the hand-over list.")
        qs = self.filter_queryset(self.get_queryset()).filter(sales_order__isnull=False)
        if request.query_params.get("unassigned"):
            qs = qs.filter(manager__isnull=True)
        if request.query_params.get("needs_planning"):
            qs = qs.filter(status="to_plan")
        return ok(ProjectSerializer(qs[:100], many=True, context={"request": request}).data)

    @action(detail=True, methods=["post"])
    def plan(self, request, pk=None):
        """Plan project: planned start and end (required), optional manager and notes. PM of the branch only."""
        s = PlanSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        project = self.get_object()
        old_manager = project.manager_id
        d = s.validated_data
        project = services.plan_project(project, request.user, d.get("start_date"), d.get("end_date"),
                                        d.get("manager"), d.get("notes"))
        if project.manager_id != old_manager:
            events.project_manager_assigned(project, request.user)
        project = self.get_queryset().get(pk=project.pk)
        return ok(ProjectSerializer(project, context={"request": request}).data, "Project planned")

    @action(detail=True, methods=["get"])
    def board(self, request, pk=None):
        """The kanban: one column per stage with its count and its cards (an employee sees their own cards)."""
        project = self.get_object()
        tasks = Task.objects.filter(project=project, parent__isnull=True).select_related("assigned_employee", "stage") \
                            .annotate(n_subtasks=Count("subtasks", distinct=True),
                                      n_subtasks_done=Count("subtasks", filter=Q(subtasks__status="completed"), distinct=True)) \
                            .order_by("deadline", "created_at")
        u = request.user
        if not (is_manager(u) or u.role_codes & BROAD_READ):
            tasks = tasks.filter(assigned_employee__user=u)
        cards = TaskSerializer(tasks, many=True, context={"request": request}).data
        columns = []
        for st in project.stages.all():
            mine = [c for c in cards if str(c["stage"]) == str(st.id)]
            columns.append({**ProjectStageSerializer(st).data, "task_count": len(mine), "cards": mine})
        return ok({"project": project.id, "can_manage": services.is_manager_of(u, project), "stages": columns,
                   "unstaged": [c for c in cards if c["stage"] is None]})

    @action(detail=True, methods=["post"], url_path="take-over")
    def take_over(self, request, pk=None):
        project = services.take_over(self.get_object(), request.user)
        events.project_manager_assigned(project, request.user)
        project = self.get_queryset().get(pk=project.pk)
        return ok(ProjectSerializer(project, context={"request": request}).data, "You are now the project manager")

    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        s = StatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        project = services.change_project_status(self.get_object(), s.validated_data["status"], request.user)
        return ok(ProjectSerializer(project, context={"request": request}).data, "Project status updated")

    @action(detail=True, methods=["get", "post"])
    def members(self, request, pk=None):
        project = self.get_object()
        if request.method == "POST":
            s = AddMemberSerializer(data=request.data)
            s.is_valid(raise_exception=True)
            m = services.add_member(project, s.validated_data["employee"], s.validated_data["role"])
            events.project_member_added(project, s.validated_data["employee"], request.user)
            return ok(MemberSerializer(m).data, "Member added", status=201)
        return ok(MemberSerializer(project.members.select_related("employee"), many=True).data)

    @action(detail=True, methods=["post"], url_path="members/remove")
    def remove_member(self, request, pk=None):
        s = RemoveMemberSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.remove_member(self.get_object(), s.validated_data["employee"])
        return ok(message="Member removed")

    @action(detail=True, methods=["get"], url_path="time-budget")
    def time_budget(self, request, pk=None):
        """Estimated hours of the tasks against hours logged in approved timesheets."""
        return ok(services.time_budget(self.get_object()))

    @action(detail=True, methods=["get"])
    def report(self, request, pk=None):
        project = self.get_object()
        tasks = project.tasks.all()
        today = datetime.date.today()
        by_status = dict(tasks.values_list("status").annotate(n=Count("id")))
        total = tasks.count()
        done = by_status.get("completed", 0)
        return ok({
            "project": project.project_code, "status": project.status,
            "members": project.members.count(), "tasks_total": total,
            "tasks_by_status": {s: by_status.get(s, 0) for s, _ in Task.Status.choices},
            "overdue_tasks": tasks.exclude(status="completed").filter(due_date__lt=today).count(),
            "progress": round(100 * done / total) if total else 0,
        })

class TaskPermission(BasePermission):
    """Super Admin and PM: full. Sales: read. Employee: read own tasks and update status on them."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if is_manager(u):
            return True
        if request.method in SAFE_METHODS:
            return bool(u.role_codes & {"sales_manager", "employee"})
        return view.action in ("set_status", "move", "done") and "employee" in u.role_codes

class TaskFilter(django_filters.FilterSet):
    branch = django_filters.UUIDFilter(field_name="project__branch_id")
    due_before = django_filters.DateFilter(field_name="due_date", lookup_expr="lt")
    managed_by_me = CurrentUserFilter(field_name="project__manager", label="Only tasks on projects I manage")
    mine = CurrentUserFilter(field_name="assigned_employee__user", label="Only tasks assigned to me")
    overdue = django_filters.BooleanFilter(method="filter_overdue", label="Open and past the deadline")

    class Meta:
        model = Task
        fields = {"status": ["exact", "in"], "priority": ["exact"], "project": ["exact"], "assigned_employee": ["exact"],
                  "parent": ["exact", "isnull"]}

    def filter_overdue(self, qs, name, value):
        return qs.filter(services.overdue_q()) if value else qs.exclude(services.overdue_q())


class TaskViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    branch_field = "project__branch_id"
    queryset = Task.objects.select_related("project", "assigned_employee", "parent", "stage").order_by("due_date")
    serializer_class = TaskSerializer
    permission_classes = [TaskPermission]
    http_method_names = ["get", "post", "put", "delete", "head", "options"]
    search_fields = ["title", "description", "project__name"]
    filterset_class = TaskFilter

    def get_queryset(self):
        qs = super().get_queryset()
        u = self.request.user
        if is_manager(u) or "sales_manager" in u.role_codes:
            return qs
        return qs.filter(assigned_employee__user=u)     # Employee: own tasks only

    def perform_create(self, serializer):
        stage = serializer.validated_data.get("stage")
        status = (stage.status if stage is not None and stage.status else "todo")
        task = serializer.save(created_by=self.request.user, status=status)
        services.ensure_member(task.project, task.assigned_employee)
        if task.stage_id is None and task.parent_id is None:
            task.stage = services.stage_for_status(task.project, task.status)
            task.save(update_fields=["stage", "updated_at"])
        events.task_assigned(task, self.request.user)

    @action(detail=True, methods=["post"])
    def move(self, request, pk=None):
        """Board drag and drop (or the stage menu on the card): {stage, confirm_open_subtasks}."""
        task = self.get_object()
        try:
            stage = ProjectStage.objects.get(pk=request.data.get("stage"), project_id=task.project_id)
        except (ProjectStage.DoesNotExist, ValueError, DjangoValidationError):
            raise ValidationError({"stage": ["Pick a stage of this project."]})
        task = services.move_task(task, stage, request.user,
                                  confirm_open_subtasks=request.data.get("confirm_open_subtasks") is True)
        return ok(TaskSerializer(task, context={"request": request}).data, f"Moved to {stage.name}")

    @action(detail=True, methods=["post"])
    def done(self, request, pk=None):
        """The subtask checkbox: {done: true|false}. The PM, or the subtask's own assignee."""
        task = services.set_subtask_done(self.get_object(), request.data.get("done") is True, request.user)
        return ok(TaskSerializer(task, context={"request": request}).data, "Subtask updated")

    def destroy(self, request, *args, **kwargs):
        services.delete_subtask(self.get_object(), request.user)
        return ok(message="Subtask deleted")

    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        return ok(StageHistorySerializer(self.get_object().stage_history.select_related("changed_by"), many=True).data)

    def perform_update(self, serializer):
        old = serializer.instance.assigned_employee_id
        task = serializer.save()
        services.ensure_member(task.project, task.assigned_employee)
        if task.assigned_employee_id and task.assigned_employee_id != old:
            events.task_assigned(task, self.request.user)

    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        new = request.data.get("status")
        if new not in dict(Task.Status.choices):
            from rest_framework.exceptions import ValidationError
            raise ValidationError({"status": ["Invalid status."]})
        task = services.change_task_status(self.get_object(), new, request.user)
        return ok(TaskSerializer(task, context={"request": request}).data, "Task status updated")

    @action(detail=False, methods=["get"])
    def overdue(self, request):
        qs = self.filter_queryset(self.get_queryset()).exclude(status="completed") \
                 .filter(due_date__lt=datetime.date.today())
        return ok(TaskSerializer(qs, many=True, context={"request": request}).data)

class StagePermission(BasePermission):
    """Read: whoever reads the project. Write: Project Managers (the branch is checked by the services)."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return is_manager(u) or bool(u.role_codes & {"sales_manager", "finance", "employee"})
        return is_manager(u)


class ProjectStageViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    """Stages of a project's board: add, rename, fold, reorder, delete (only an empty custom stage)."""
    branch_field = "project__branch_id"
    queryset = ProjectStage.objects.select_related("project").annotate(task_count=Count("tasks"))
    serializer_class = ProjectStageSerializer
    permission_classes = [StagePermission]
    filterset_fields = ["project"]
    http_method_names = ["get", "post", "put", "patch", "delete", "head", "options"]

    def get_queryset(self):
        qs = super().get_queryset()
        u = self.request.user
        if u.is_super_admin or (u.role_codes & BROAD_READ):
            return qs
        return qs.filter(project__members__employee__user=u).distinct()

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        project = s.validated_data["project"]
        if not request.user.is_super_admin and project.branch_id not in request.user.branch_ids():
            raise ValidationError({"project": ["You do not have access to this project's branch."]})
        st = services.add_stage(project, request.user, s.validated_data["name"], s.validated_data.get("folded", False))
        return ok(ProjectStageSerializer(st).data, "Stage added", status=201)

    def update(self, request, *args, **kwargs):
        st = self.get_object()
        st = services.update_stage(st, request.user, request.data.get("name"), request.data.get("folded"))
        return ok(ProjectStageSerializer(st).data, "Stage saved")

    def destroy(self, request, *args, **kwargs):
        services.delete_stage(self.get_object(), request.user)
        return ok(message="Stage deleted")

    @action(detail=False, methods=["post"])
    def reorder(self, request):
        """{project, order: [stage ids, left to right]}"""
        project = Project.objects.filter(pk=request.data.get("project")).first() if request.data.get("project") else None
        if project is None or (not request.user.is_super_admin and project.branch_id not in request.user.branch_ids()):
            raise ValidationError({"project": ["Pick one of your projects."]})
        stages = services.reorder_stages(project, request.user, request.data.get("order") or [])
        return ok(ProjectStageSerializer(stages, many=True).data, "Stages reordered")
