import datetime
from django.db import transaction
from rest_framework.exceptions import ValidationError, PermissionDenied
from .models import Project, ProjectMember, Task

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


def ensure_default_stages(project):
    """Filled in by the stages step; planning a project creates its board."""
    return None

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
    task.status = new_status
    task.save(update_fields=["status", "updated_at"])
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
