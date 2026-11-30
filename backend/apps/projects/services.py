import datetime
from decimal import Decimal
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Project, ProjectMember, ProjectStage, Task, TaskStageHistory

PROJECT_TRANSITIONS = {
    "to_plan": {"cancelled"},                 # to "planned" only through plan_project (it sets the dates)
    "draft": {"planned", "cancelled"},
    "planned": {"active", "on_hold", "cancelled"},
    "active": {"on_hold", "completed", "cancelled"},
    "on_hold": {"active", "cancelled"},
    "completed": set(),
    "cancelled": set(),
}
TASK_TRANSITIONS = {
    "todo": {"in_progress"},
    "in_progress": {"todo", "review"},
    "review": {"in_progress", "completed"},
    "completed": {"in_progress"},
}
CLOSED = ("completed", "cancelled")
NEEDS_DATES = "Set the planned start and end dates to begin."


def is_planned(project):
    """A project can start or receive tasks once it has both planned dates."""
    return project.status != "to_plan" and bool(project.start_date and project.end_date)


def check_pm_of_branch(user, project):
    """Planning and stages belong to a Project Manager of the project's branch (or the Super Admin)."""
    if user.is_super_admin:
        return
    if "project_manager" not in user.role_codes or project.branch_id not in user.branch_ids():
        raise PermissionDenied("Only a project manager of this branch can do this.")


@transaction.atomic
def plan_project(project, user, start_date, end_date, manager=None, notes=""):
    """The PM sets the planned dates (both required, end not before start). A project to plan becomes Planned and
    gets its default stages. Re-planning later only changes the dates, manager and notes."""
    project = Project.objects.select_for_update().get(pk=project.pk)
    check_pm_of_branch(user, project)
    if project.status in CLOSED:
        raise ValidationError({"status": [f"A {project.status} project cannot be planned."]})
    errors = {}
    if not start_date:
        errors["start_date"] = ["Enter the planned start date."]
    if not end_date:
        errors["end_date"] = ["Enter the planned end date."]
    if start_date and end_date and end_date < start_date:
        errors["end_date"] = ["The planned end cannot be before the planned start."]
    if errors:
        raise ValidationError(errors)
    manager = manager or project.manager or (None if user.is_super_admin else user)
    check_manager(manager, project.branch)
    project.start_date, project.end_date, project.manager = start_date, end_date, manager
    if notes is not None:
        project.planning_notes = notes
    if project.status in ("to_plan", "draft"):
        project.status = "planned"
    project.save()                                   # audited (projects.Project)
    ensure_default_stages(project)
    return project


# ---------- tasks: deadline, overdue, time budget ----------

def overdue_q(now=None):
    """Open tasks whose deadline (date and time) has passed. The dashboards and the ?overdue filter use this."""
    return Q(deadline__lt=now or timezone.now()) & ~Q(status="completed")


def is_overdue(task):
    return task.status != "completed" and task.deadline is not None and task.deadline < timezone.now()


def logged_hours(task):
    """Hours in approved timesheets on the task (and, for a task with subtasks, on its subtasks)."""
    annotated = getattr(task, "logged", None)
    if annotated is not None:
        return annotated
    from apps.timesheets.models import Timesheet
    return Timesheet.objects.filter(Q(task=task) | Q(task__parent=task), status="approved") \
                            .aggregate(t=Sum("hours"))["t"] or Decimal("0")


def time_budget(project):
    """Estimated hours of the project's tasks against hours logged in approved timesheets."""
    from apps.timesheets.models import Timesheet
    estimated = project.tasks.filter(parent__isnull=True).aggregate(t=Sum("estimated_hours"))["t"] or Decimal("0")
    logged = Timesheet.objects.filter(project=project, status="approved").aggregate(t=Sum("hours"))["t"] or Decimal("0")
    return {"estimated_hours": estimated, "logged_hours": logged, "remaining_hours": estimated - logged}


def ensure_member(project, employee):
    """An assignee joins the project team (so they see the project and can log time on it)."""
    if employee is not None and not ProjectMember.objects.filter(project=project, employee=employee).exists():
        ProjectMember.objects.create(project=project, employee=employee, role="Assignee")


# ---------- stages (the project board) ----------

DEFAULT_STAGES = (("To do", "todo"), ("In progress", "in_progress"), ("Review", "review"), ("Done", "completed"))


def ensure_default_stages(project):
    """A planned project gets the four default stages, once."""
    if project.stages.exists():
        return
    for sequence, (name, status) in enumerate(DEFAULT_STAGES):
        ProjectStage.objects.create(project=project, name=name, sequence=sequence, status=status)
    for status, stage in ((st.status, st) for st in project.stages.all()):
        project.tasks.filter(status=status, stage__isnull=True).update(stage=stage)


def stage_for_status(project, status):
    return project.stages.filter(status=status).order_by("sequence").first()


def _record_move(task, old_stage, old_status, user):
    TaskStageHistory.objects.create(task=task, from_stage=old_stage.name if old_stage else "",
                                    to_stage=task.stage.name if task.stage else "", from_status=old_status or "",
                                    to_status=task.status, changed_by=user)


def _clean_stage_name(project, name, exclude=None):
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": ["Enter the stage name."]})
    clash = project.stages.filter(name__iexact=name)
    if exclude is not None:
        clash = clash.exclude(pk=exclude.pk)
    if clash.exists():
        raise ValidationError({"name": [f'This project already has a stage named "{name}".']})
    return name


@transaction.atomic
def add_stage(project, user, name, folded=False):
    check_pm_of_branch(user, project)
    if not is_planned(project):
        raise ValidationError({"project": [NEEDS_DATES]})
    last = project.stages.order_by("-sequence").first()
    return ProjectStage.objects.create(project=project, name=_clean_stage_name(project, name),
                                       sequence=(last.sequence + 1) if last else 0, folded=folded)


@transaction.atomic
def update_stage(stage, user, name=None, folded=None):
    check_pm_of_branch(user, stage.project)
    if name is not None:
        stage.name = _clean_stage_name(stage.project, name, exclude=stage)
    if folded is not None:
        stage.folded = folded
    stage.save()
    return stage


@transaction.atomic
def delete_stage(stage, user):
    check_pm_of_branch(user, stage.project)
    if stage.status:
        raise ValidationError({"stage": [f'"{stage.name}" stands for the task status "{stage.status}" '
                                         "and cannot be deleted. You can rename it."]})
    n = stage.tasks.count()
    if n:
        raise ValidationError({"stage": [f'"{stage.name}" still has {n} task(s). Move them to another stage first.']})
    stage.delete()


@transaction.atomic
def reorder_stages(project, user, order):
    check_pm_of_branch(user, project)
    ids = [str(i) for i in order]
    current = {str(st.id): st for st in project.stages.select_for_update()}
    if sorted(ids) != sorted(current):
        raise ValidationError({"order": ["Send every stage of the project exactly once."]})
    for sequence, sid in enumerate(ids):
        st = current[sid]
        if st.sequence != sequence:
            st.sequence = sequence
            st.save(update_fields=["sequence", "updated_at"])
    return list(project.stages.all())


@transaction.atomic
def move_task(task, stage, user, confirm_open_subtasks=False):
    """Drag and drop on the board. A default stage sets its status; a custom stage keeps the status.
    The PM of the branch moves any card; the assignee moves their own card between default stages along the usual
    status steps, never into or out of Done, and never into a custom stage."""
    task = Task.objects.select_for_update(of=("self",)).select_related("project", "stage", "assigned_employee").get(pk=task.pk)
    if stage.project_id != task.project_id:
        raise ValidationError({"stage": ["This stage belongs to another project."]})
    if task.parent_id:
        raise ValidationError({"stage": ["Subtasks have no stage: tick them in their task."]})
    if task.stage_id == stage.id:
        return task
    project = task.project
    if project.status not in ("planned", "active"):
        raise ValidationError({"stage": [f"Tasks cannot be moved while the project is '{project.status}'."]})
    new_status = stage.status or task.status
    if not is_manager_of(user, project):
        own = task.assigned_employee_id and task.assigned_employee.user_id == user.id
        if not own:
            raise PermissionDenied("You can only move your own tasks.")
        if not stage.status:
            raise PermissionDenied("Only a project manager can move a task to this stage.")
        if "completed" in (new_status, task.status):
            raise PermissionDenied("Only a project manager can complete or reopen a task.")
        if new_status != task.status and new_status not in TASK_TRANSITIONS[task.status]:
            raise ValidationError({"stage": [f"A task cannot go from '{task.status}' to '{new_status}' in one step."]})
    if new_status == "completed" and task.status != "completed":
        check_subtasks_before_done(task, confirm_open_subtasks, user)
    old_stage, old_status = task.stage, task.status
    task.stage, task.status = stage, new_status
    task.save(update_fields=["stage", "status", "updated_at"])         # audited as a status change
    _record_move(task, old_stage, old_status, user)
    return task


def is_manager_of(user, project):
    return user.is_super_admin or ("project_manager" in user.role_codes and project.branch_id in user.branch_ids())


def check_subtasks_before_done(task, confirm, user):
    """A task cannot be Done while subtasks are open, unless the PM confirms: then they are closed with it."""
    open_subtasks = task.subtasks.exclude(status="completed")
    n = open_subtasks.count()
    if not n:
        return
    if not confirm:
        raise ValidationError({"subtasks": [f"{n} subtask(s) are still open. Tick them first, or confirm to close "
                                            "the task and its open subtasks."]})
    if not is_manager_of(user, task.project):
        raise PermissionDenied("Only a project manager can close a task with open subtasks.")
    for sub in open_subtasks:
        sub.status = "completed"
        sub.save(update_fields=["status", "updated_at"])         # audited


# ---------- subtasks ----------

def check_subtask(parent, attrs, instance=None):
    """One level only; a subtask's deadline is not after its parent's."""
    errors = {}
    if parent.parent_id:
        errors["parent"] = ["A subtask cannot have subtasks of its own."]
    deadline = attrs.get("deadline", getattr(instance, "deadline", None))
    if deadline and parent.deadline and deadline > parent.deadline:
        when = timezone.localtime(parent.deadline).strftime("%b %d, %Y %H:%M").replace(" 0", " ")
        errors["deadline"] = [f"A subtask's deadline cannot be after its task's deadline ({when})."]
    if errors:
        raise ValidationError(errors)


@transaction.atomic
def set_subtask_done(task, done, user):
    """The done checkbox: the PM of the branch, or the subtask's own assignee."""
    task = Task.objects.select_for_update(of=("self",)).select_related("project", "assigned_employee").get(pk=task.pk)
    if not task.parent_id:
        raise ValidationError({"done": ["Only subtasks have a done checkbox. Move the task to Done on the board."]})
    if task.project.status not in ("planned", "active"):
        raise ValidationError({"done": [f"Tasks cannot be changed while the project is '{task.project.status}'."]})
    own = task.assigned_employee_id and task.assigned_employee.user_id == user.id
    if not (is_manager_of(user, task.project) or own):
        raise PermissionDenied("You can only tick your own subtasks.")
    new = "completed" if done else "todo"
    if task.status != new:
        task.status = new
        task.save(update_fields=["status", "updated_at"])         # audited as a status change
    return task


@transaction.atomic
def delete_subtask(task, user):
    if not task.parent_id:
        raise ValidationError({"task": ["Tasks are not deleted; only subtasks can be."]})
    if not is_manager_of(user, task.project):
        raise PermissionDenied("Only a project manager can delete a subtask.")
    if task.timesheets.exists():
        raise ValidationError({"task": ["This subtask has timesheets and cannot be deleted."]})
    task.delete()

def next_project_code():
    year = datetime.date.today().year
    last = Project.objects.filter(project_code__startswith=f"PRJ-{year}-").order_by("-project_code").first()
    n = int(last.project_code.split("-")[-1]) + 1 if last else 1
    return f"PRJ-{year}-{n:05d}"

def check_manager(manager, branch):
    if manager is None:
        raise ValidationError({"manager": ["Select a project manager."]})
    if not (manager.is_super_admin or "project_manager" in manager.role_codes):
        raise ValidationError({"manager": ["Manager must have the Project Manager role."]})
    if not manager.is_super_admin and branch.id not in manager.branch_ids():
        raise ValidationError({"manager": ["Manager has no access to this branch."]})

@transaction.atomic
def change_project_status(project, new_status, user):
    project = Project.objects.select_for_update().get(pk=project.pk)
    if new_status not in PROJECT_TRANSITIONS[project.status]:
        raise ValidationError({"status": [f"Cannot change from '{project.status}' to '{new_status}'."]})
    if new_status in ("planned", "active") and not is_planned(project):
        raise ValidationError({"status": [NEEDS_DATES]})
    if new_status == "active" and not project.manager_id:
        raise ValidationError({"manager": ["Assign a project manager before starting the project."]})
    if new_status == "completed":
        open_tasks = project.tasks.exclude(status="completed").count()
        if open_tasks:
            raise ValidationError({"status": [f"{open_tasks} task(s) are not completed yet."]})
    project.status = new_status
    project.save(update_fields=["status", "updated_at"])
    return project

def check_project_employee(employee, project, field="assigned_employee"):
    """Project work goes to active employees of the Project department, in the project's branch."""
    if employee.branch_id != project.branch_id:
        raise ValidationError({field: ["Employee belongs to a different branch."]})
    if employee.status != "active":
        raise ValidationError({field: ["Only active employees can be assigned."]})
    if employee.work_department != "project":
        raise ValidationError({field: ["Only employees of the Project department can work on projects."]})


@transaction.atomic
def add_member(project, employee, role=""):
    if project.status in CLOSED:
        raise ValidationError({"project": [f"Cannot change members of a {project.status} project."]})
    check_project_employee(employee, project, "employee")
    if ProjectMember.objects.filter(project=project, employee=employee).exists():
        raise ValidationError({"employee": ["Employee is already a project member."]})
    return ProjectMember.objects.create(project=project, employee=employee, role=role)

@transaction.atomic
def remove_member(project, employee):
    member = ProjectMember.objects.filter(project=project, employee=employee).first()
    if not member:
        raise ValidationError({"employee": ["Employee is not a member of this project."]})
    if Task.objects.filter(project=project, assigned_employee=employee).exclude(status="completed").exists():
        raise ValidationError({"employee": ["Reassign this employee's open tasks first."]})
    member.delete()

@transaction.atomic
def change_task_status(task, new_status, user):
    task = Task.objects.select_for_update().get(pk=task.pk)
    project = task.project
    if project.status not in ("planned", "active"):
        raise ValidationError({"status": [f"Tasks cannot be worked on while the project is '{project.status}'."]})
    if new_status not in TASK_TRANSITIONS[task.status]:
        raise ValidationError({"status": [f"Cannot change from '{task.status}' to '{new_status}'."]})
    is_manager = user.is_super_admin or "project_manager" in user.role_codes
    if not is_manager:
        own = task.assigned_employee_id and task.assigned_employee.user_id == user.id
        if not own:
            raise PermissionDenied("You can only update your own tasks.")
        if "completed" in (new_status, task.status):
            raise PermissionDenied("Only a project manager can complete or reopen a task.")
    if new_status == "completed":
        check_subtasks_before_done(task, False, user)
    old_stage, old_status = task.stage, task.status
    task.status = new_status
    mapped = stage_for_status(project, new_status)
    if mapped is not None and not (task.stage and not task.stage.status and new_status != "completed"):
        task.stage = mapped                     # the card follows the status (a custom stage keeps it, except Done)
    task.save(update_fields=["status", "stage", "updated_at"])
    if task.stage_id and (task.stage_id != (old_stage.id if old_stage else None) or old_status != new_status):
        _record_move(task, old_stage, old_status, user)
    return task

def create_handover_project(name, client, branch, budget, description, user):
    """Project created automatically from a confirmed quotation: "To plan", no dates. A branch PM plans it."""
    return Project.objects.create(
        project_code=next_project_code(), name=name, client=client, branch=branch, manager=None,
        description=description, start_date=None, end_date=None, budget=budget, status="to_plan", created_by=user)


@transaction.atomic
def take_over(project, user):
    project = Project.objects.select_for_update().get(pk=project.pk)
    if project.manager_id:
        raise ValidationError({"manager": ["This project already has a project manager."]})
    if project.status in CLOSED:
        raise ValidationError({"status": [f"A {project.status} project cannot be taken over."]})
    check_manager(user, project.branch)
    project.manager = user
    project.save(update_fields=["manager", "updated_at"])
    return project
