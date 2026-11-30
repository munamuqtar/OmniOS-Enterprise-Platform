import datetime
from io import StringIO
from django.core.management import call_command
from django.test import TestCase, override_settings


@override_settings(DEBUG=True)
class SeedDemoTests(TestCase):
    """seed_demo runs end to end on an empty database and fills every screen."""

    def test_seed_demo_builds_consistent_data(self):
        from apps.branches.models import Branch
        from apps.crm.models import Opportunity
        from apps.finance.models import FinanceOrder, Invoice
        from apps.sales.models import Quote, SalesOrder, Tax
        out = StringIO()
        call_command("seed_demo", stdout=out)
        self.assertIn("Demo data created", out.getvalue())
        self.assertEqual(set(Branch.objects.values_list("name", flat=True)), {"Mogadishu", "Hargeisa", "Nairobi"})
        self.assertEqual(set(Opportunity.objects.values_list("stage", flat=True)),
                         {"new", "qualified", "proposition", "approved", "lost"})
        self.assertEqual(set(Quote.objects.values_list("status", flat=True)),
                         {"draft", "pending_approval", "approved", "rejected", "expired"})
        self.assertEqual(SalesOrder.objects.count(), FinanceOrder.objects.count())
        self.assertEqual(set(FinanceOrder.objects.values_list("status", flat=True)), {"to_invoice", "invoiced"})
        self.assertTrue(Invoice.objects.filter(invoice_source="order").exists())
        self.assertEqual(Tax.objects.values("branch").distinct().count(), 3)
        from apps.hr.models import Attendance, Expense, Payslip, TimeOffRequest
        self.assertTrue(Attendance.objects.exists())
        self.assertEqual(set(Expense.objects.values_list("status", flat=True)),
                         {"draft", "submitted", "approved", "rejected", "reimbursed"})
        self.assertEqual(set(TimeOffRequest.objects.values_list("status", flat=True)), {"pending", "approved", "rejected"})
        self.assertEqual(set(Payslip.objects.values_list("status", flat=True)), {"draft", "confirmed", "paid"})
        self.assertTrue(Payslip.objects.filter(unpaid_leave_deduction__gt=0).exists())
        from apps.crm.models import Activity
        self.assertEqual(set(Activity.objects.values_list("status", flat=True)), {"planned", "done"})
        from django.utils import timezone
        self.assertTrue(Activity.objects.filter(status="planned", due_at__lt=timezone.now()).exists())      # overdue
        self.assertTrue(Activity.objects.filter(status="planned", due_at__date=timezone.localdate(),
                                                due_at__gt=timezone.now()).exists())                        # later today
        self.assertFalse(Activity.objects.filter(due_at=None).exists())
        from apps.projects.models import Project, ProjectStage, Task
        self.assertTrue(Project.objects.filter(status="to_plan", start_date=None).exists())           # a project to plan
        erp = Project.objects.get(stages__name="Testing")
        self.assertEqual(list(erp.stages.values_list("name", flat=True)), ["To do", "In progress", "Review", "Done", "Testing"])
        self.assertTrue(Task.objects.filter(parent__isnull=False, status="completed").exists())
        self.assertTrue(Task.objects.filter(parent__isnull=False).exclude(status="completed").exists())
        self.assertFalse(Task.objects.filter(deadline=None).exists())
        self.assertEqual(Task.objects.get(stage__name="Testing").status, "review")
        self.assertFalse(Task.objects.filter(parent__isnull=True, project__stages__isnull=False, stage=None).exists())
        self.assertEqual(ProjectStage.objects.filter(project__status="to_plan").count(), 0)
        self.assertEqual(set(Opportunity.objects.values_list("priority", flat=True)), {0, 1, 2, 3, 4, 5})
        self.assertTrue(Quote.objects.filter(client__email="ops@kaah.test").exists())
        from apps.accounts.models import User
        for branch in Branch.objects.all():
            staff = User.objects.filter(branches=branch)
            for role in ("sales_manager", "project_manager", "finance", "hr"):
                self.assertTrue(staff.filter(roles__code=role).exists(), (branch.name, role))
            for dept in ("sales", "finance", "project"):
                self.assertTrue(staff.filter(roles__code="employee", employee_profile__work_department=dept).exists(), (branch.name, dept))
        self.assertGreater(User.objects.filter(branches__name="Mogadishu").count(), User.objects.filter(branches__name="Nairobi").count())
        self.assertFalse(User.objects.filter(roles__code="sales").exists())
        call_command("seed_demo", stdout=StringIO())                       # a second run is a no-op
        self.assertEqual(Branch.objects.count(), 3)
