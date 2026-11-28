from django.core.management.base import BaseCommand
from apps.access_control.models import Role

ROLES = [
    ("super_admin", "Super Admin", "Full system access"),
    ("hr", "HR", "Employees and recruitment"),
    ("sales_manager", "Sales Manager", "Manages the Sales department of a branch: team pipeline, confirms quotations"),
    ("finance", "Finance", "Invoices, payments, reimbursements, payroll payments"),
    ("project_manager", "Project Manager", "Manages the Project department of a branch: projects, tasks, timesheet review"),
    ("employee", "Employee", "Own work and profile; works in a department (Sales, Finance, Project, ...)"),
]

class Command(BaseCommand):
    help = "Seed the 6 official roles"

    def handle(self, *args, **opts):
        for code, name, desc in ROLES:
            Role.objects.update_or_create(code=code, defaults={"name": name, "description": desc})
        self.stdout.write(self.style.SUCCESS("Roles seeded"))