import uuid
from decimal import Decimal
from django.db.models import Count, Q, Sum
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.permissions import HasRole
from apps.core.responses import ok
from apps.core.filters import sum_by_currency
from apps.crm.access import quotes_to_confirm, sees_whole_branch
from apps.crm import services as crm_services
from apps.crm.models import Client, Lead, Opportunity
from apps.finance import services as finance_services
from apps.finance.models import BankAccount, FinanceOrder, Invoice, Payment
from django.utils import timezone
from apps.hr import services as hr_services
from apps.hr.models import Attendance, Employee, Expense, TimeOffRequest
from apps.projects import services as project_services
from apps.projects.models import Project, Task
from apps.recruitment.models import RecruitmentApplication
from apps.sales import services as sales_services
from apps.sales.models import Quote, SalesOrder
from apps.timesheets.models import Timesheet
from . import drilldown

ZERO = Decimal("0")
OPEN_INVOICE = ("issued", "partially_paid", "overdue")
COUNTED = ("confirmed", "reconciled")
OPEN_PIPELINE = ("new", "qualified", "proposition")

def branch_ids(request):
    """None means 'all branches' (Super Admin only). Otherwise the branches the user may see."""
    u = request.user
    wanted = request.query_params.get("branch")
    if wanted:
        try:
            wanted = uuid.UUID(wanted)
        except ValueError:
            raise ValidationError({"branch": ["Invalid branch id."]})
    if u.is_super_admin:
        return [wanted] if wanted else None
    allowed = u.branch_ids()
    if wanted:
        if wanted not in allowed:
            raise PermissionDenied("You do not have access to this branch.")
        return [wanted]
    return allowed

def scope(qs, field, ids):
    return qs if ids is None else qs.filter(**{f"{field}__in": ids})

def counts_by(qs, field):
    return {r[field]: r["n"] for r in qs.values(field).annotate(n=Count("id")).order_by()}

def fill(counts, choices):
    return {key: counts.get(key, 0) for key, _ in choices}

class DashboardView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return ok(self.build(request, branch_ids(request)))

class ExecutiveDashboard(DashboardView):
    permission_classes = [IsAuthenticated, HasRole.of()]       # Super Admin only

    def build(self, request, ids):
        finance_services.mark_overdue()
        branches = Branch.objects.all() if ids is None else Branch.objects.filter(id__in=ids)
        projects = scope(Project.objects.all(), "branch_id", ids)
        quotes = scope(Quote.objects.all(), "branch_id", ids)
        invoices = scope(Invoice.objects.all(), "branch_id", ids)
        payments = scope(Payment.objects.all(), "invoice__branch_id", ids)
        timesheets = scope(Timesheet.objects.all(), "project__branch_id", ids)
        logs = scope(AuditLog.objects.select_related("user"), "branch_id", ids)[:10]
        return {
            "kpis": {
                "total_employees": scope(Employee.objects.all(), "branch_id", ids).count(),
                "total_branches": branches.count(),
                "total_clients": scope(Client.objects.all(), "branch_id", ids).count(),
                "total_leads": scope(Lead.objects.all(), "branch_id", ids).count(),
                "total_opportunities": scope(Opportunity.objects.all(), "branch_id", ids).count(),
                "active_projects": projects.filter(status="active").count(),
                "pending_quotations": quotes.filter(status="pending_approval").count(),
                "total_invoices": invoices.exclude(status="cancelled").count(),
                "outstanding_balance": sum_by_currency(invoices.filter(status__in=OPEN_INVOICE), "balance"),
                "payments_received": sum_by_currency(payments.filter(status__in=COUNTED), "amount", "invoice__currency"),
            },
            "projects_by_status": fill(counts_by(projects, "status"), Project.Status.choices),
            "invoices_by_status": fill(counts_by(invoices, "status"), Invoice.Status.choices),
            "payments_by_status": fill(counts_by(payments, "status"), Payment.Status.choices),
            "pending_approvals": {"quotations": quotes.filter(status="pending_approval").count(),
                                  "timesheets": timesheets.filter(status="submitted").count()},
            "recent_activity": [{"user": l.user.username if l.user else "system", "action": l.action,
                                 "module": l.module, "record": l.record_repr, "at": l.created_at} for l in logs],
            "drilldown": drilldown.executive(request),
        }

class HRDashboard(DashboardView):
    permission_classes = [IsAuthenticated, HasRole.of("hr")]

    def build(self, request, ids):
        today = timezone.localdate()
        employees = scope(Employee.objects.all(), "branch_id", ids)
        apps_qs = scope(RecruitmentApplication.objects.all(), "branch_id", ids)
        time_off = scope(TimeOffRequest.objects.all(), "employee__branch_id", ids)
        expenses = scope(Expense.objects.all(), "employee__branch_id", ids)
        attendance = scope(Attendance.objects.filter(date=today), "employee__branch_id", ids)
        by_branch = employees.values("branch__name").annotate(n=Count("id")).order_by("branch__name")
        return {
            "kpis": {
                "headcount": employees.filter(status__in=("active", "on_leave")).count(),
                "present_today": attendance.values("employee").distinct().count(),
                "on_leave_today": time_off.filter(status="approved", start_date__lte=today, end_date__gte=today).count(),
                "pending_time_off": time_off.filter(status="pending").count(),
                "pending_expenses": expenses.filter(status="submitted", project__isnull=True).count(),
                "total_employees": employees.count(),
                "active_employees": employees.filter(status="active").count(),
                "recruitment_applications": apps_qs.count(),
                "hired_candidates": apps_qs.filter(stage="hired").count(),
            },
            "interview_pipeline": fill(counts_by(apps_qs, "stage"), RecruitmentApplication.Stage.choices),
            "employees_by_branch": [{"branch": r["branch__name"], "count": r["n"]} for r in by_branch],
            "headcount_by_department": fill(counts_by(employees.filter(status__in=("active", "on_leave")), "work_department"),
                                            Employee.WorkDepartment.choices),
            "time_off_by_status": fill(counts_by(time_off, "status"), TimeOffRequest.Status.choices),
            "drilldown": drilldown.hr(request),
        }


class MyDashboard(APIView):
    """Personal dashboard for anyone with an employee profile."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        emp = getattr(request.user, "employee_profile", None)
        if emp is None:
            raise PermissionDenied("Your account is not linked to an employee profile.")
        attendance_hours, timesheet_hours = hr_services.hours_this_week(emp)
        tasks = Task.objects.filter(assigned_employee=emp).exclude(status="completed")
        balance = hr_services.balance(emp)
        open_row = Attendance.objects.filter(employee=emp, check_out__isnull=True).first()
        return ok({
            "kpis": {
                "attendance_hours_this_week": attendance_hours,
                "timesheet_hours_this_week": timesheet_hours,
                "open_tasks": tasks.count(),
                "overdue_tasks": tasks.filter(project_services.overdue_q()).count(),      # deadline passed
                "annual_leave_remaining": balance["annual"]["remaining"],
                "sick_leave_remaining": balance["sick"]["remaining"],
                "pending_expenses": emp.expenses.filter(status="submitted").count(),
            },
            "checked_in_since": timezone.localtime(open_row.check_in) if open_row else None,
            "leave_balance": {t: v["remaining"] if v["remaining"] is not None else "no limit" for t, v in balance.items()},
            "tasks_by_status": fill(counts_by(Task.objects.filter(assigned_employee=emp), "status"), Task.Status.choices),
            "drilldown": drilldown.me(request),
        })


class SalesDashboard(DashboardView):
    """Sales employees see their own work; the Sales Manager (and Super Admin) see the team."""
    permission_classes = [IsAuthenticated, HasRole.of("sales")]

    def build(self, request, ids):
        sales_services.mark_expired()
        u = request.user
        team = sees_whole_branch(u)
        leads = scope(Lead.objects.all(), "branch_id", ids)
        opps = scope(Opportunity.objects.all(), "branch_id", ids)
        quotes = scope(Quote.objects.all(), "branch_id", ids)
        orders = scope(SalesOrder.objects.all(), "branch_id", ids)
        if not team:
            opps, quotes, orders = opps.filter(owner=u), quotes.filter(salesperson=u), orders.filter(quote__salesperson=u)
        open_opps = opps.filter(stage__in=OPEN_PIPELINE)
        # Opportunities (the ones this user sees) with one of their own planned activities due later today or
        # overdue: the cards link to the opportunity list with the same filter, so card and list count the same.
        def with_my(kind):
            return opps.filter(pk__in=crm_services.due_activities(kind).filter(assigned_to=u).values("opportunity")).count()
        by_stage = {r["stage"]: r["t"] or ZERO
                    for r in opps.values("stage").annotate(t=Sum("expected_revenue")).order_by()}
        data = {
            "kpis": {
                "leads": leads.count(),
                "qualified_leads": leads.filter(status="qualified").count(),
                "opportunities": opps.count(),
                "approved_opportunities": opps.filter(stage="approved").count(),
                "lost_opportunities": opps.filter(stage="lost").count(),
                "pipeline_value": open_opps.aggregate(t=Sum("expected_revenue"))["t"] or ZERO,
                "quotations": quotes.count(),
                "pending_approvals": quotes.filter(status="pending_approval").count(),
                "confirmed_orders": orders.count(),
                "orders_value": sum_by_currency(orders, "total"),
                "my_activities_due_today": with_my("today"),
                "my_activities_overdue": with_my("overdue"),
            },
            "leads_by_status": fill(counts_by(leads, "status"), Lead.Status.choices),
            "opportunities_by_stage": fill(counts_by(opps, "stage"), Opportunity.Stage.choices),
            "pipeline_value_by_stage": {s: by_stage.get(s, ZERO) for s, _ in Opportunity.Stage.choices},
            "quotations_by_status": fill(counts_by(quotes, "status"), Quote.Status.choices),
        }
        if team:
            data["kpis"]["quotations_to_confirm"] = quotes_to_confirm(u, quotes).count()
            rows = open_opps.values("owner__first_name", "owner__last_name", "owner__username") \
                            .annotate(n=Count("id"), t=Sum("expected_revenue")).order_by("-t")
            data["team_pipeline"] = [{"salesperson": f"{r['owner__first_name']} {r['owner__last_name']}".strip()
                                      or r["owner__username"] or "Unassigned",
                                      "open_opportunities": r["n"], "pipeline_value": r["t"] or ZERO} for r in rows]
        data["drilldown"] = drilldown.sales(request, team)
        return data


class ProjectsDashboard(DashboardView):
    permission_classes = [IsAuthenticated, HasRole.of("project_manager")]

    def build(self, request, ids):
        overdue = project_services.overdue_q()
        branch_projects = scope(Project.objects.all(), "branch_id", ids)
        projects = branch_projects
        if not request.user.is_super_admin:
            projects = projects.filter(manager=request.user)       # PM: only projects they manage
        tasks = Task.objects.filter(project__in=projects)
        top = tasks.filter(parent__isnull=True)                    # board tasks (subtasks are counted in their task)
        open_work = tasks.exclude(status="completed")
        sheets = Timesheet.objects.filter(project__in=projects)
        active = projects.filter(status="active").annotate(
            n=Count("tasks", distinct=True),
            done=Count("tasks", filter=Q(tasks__status="completed"), distinct=True)).order_by("-created_at")[:10]
        data = {
            "kpis": {
                # to plan: every hand-over of the PM's branches, also those nobody has taken over yet
                "projects_to_plan": branch_projects.filter(status="to_plan").count(),
                "active_projects": projects.filter(status="active").count(),
                "completed_projects": projects.filter(status="completed").count(),
                "total_tasks": top.count(),
                "tasks_to_do": top.filter(status="todo").count(),
                "tasks_in_progress": top.filter(status="in_progress").count(),
                "tasks_in_review": top.filter(status="review").count(),
                "tasks_done": top.filter(status="completed").count(),
                "overdue_tasks": tasks.filter(overdue).count(),
                "pending_timesheets": sheets.filter(status="submitted").count(),
                "approved_timesheets": sheets.filter(status="approved").count(),
                "approved_hours": sheets.filter(status="approved").aggregate(t=Sum("hours"))["t"] or ZERO,
            },
            "projects_by_status": fill(counts_by(projects, "status"), Project.Status.choices),
            "tasks_by_status": fill(counts_by(tasks, "status"), Task.Status.choices),
            "project_progress": [{"id": p.id, "project_code": p.project_code, "name": p.name,
                                  "progress": round(100 * p.done / p.n) if p.n else 0} for p in active],
            "tasks_by_employee": [
                {"employee": f"{r['assigned_employee__first_name']} {r['assigned_employee__last_name']}",
                 "open_tasks": r["open"], "overdue_tasks": r["overdue"], "estimated_hours": r["hours"] or ZERO}
                for r in tasks.exclude(status="completed").filter(assigned_employee__isnull=False)
                .values("assigned_employee__first_name", "assigned_employee__last_name")
                .annotate(open=Count("id"), overdue=Count("id", filter=overdue),
                          hours=Sum("estimated_hours")).order_by("-overdue", "-open")],
        }
        # One card per employee: their open tasks and subtasks on these projects.
        people = open_work.filter(assigned_employee__isnull=False).values(
            "assigned_employee", "assigned_employee__first_name", "assigned_employee__last_name") \
            .annotate(n=Count("id")).order_by("assigned_employee__first_name", "assigned_employee__last_name")
        labels = {}
        for r in people:
            key = f"employee_{r['assigned_employee'].hex}"
            data["kpis"][key] = r["n"]
            labels[key] = f"Open tasks · {r['assigned_employee__first_name']} {r['assigned_employee__last_name']}".strip()
        data["labels"] = labels
        data["drilldown"] = drilldown.projects(request, [r["assigned_employee"] for r in people])
        return data

class FinanceDashboard(DashboardView):
    permission_classes = [IsAuthenticated, HasRole.of("finance", "finance_team")]

    def build(self, request, ids):
        finance_services.mark_overdue()
        invoices = scope(Invoice.objects.all(), "branch_id", ids)
        payments = scope(Payment.objects.all(), "invoice__branch_id", ids)
        to_invoice = scope(FinanceOrder.objects.filter(status="to_invoice"), "branch_id", ids)
        by_pay = payments.values("status", "invoice__currency").annotate(count=Count("id"), total=Sum("amount")).order_by()
        billed = invoices.filter(status__in=drilldown.BILLED)          # issued or later, not drafts or cancelled
        by_payment = {s: billed.filter(finance_services.PAYMENT_STATUS_Q[s]) for s in finance_services.PAYMENT_STATUSES}
        kpis = {
            "orders_to_invoice": to_invoice.count(),
            "orders_to_invoice_value": sum_by_currency(to_invoice, "total"),
            "total_invoices": invoices.exclude(status="cancelled").count(),
            "unpaid_invoices": by_payment["unpaid"].count(),
            "unpaid_amount": sum_by_currency(by_payment["unpaid"], "balance"),
            "partial_invoices": by_payment["partial"].count(),
            "partial_balance": sum_by_currency(by_payment["partial"], "balance"),
            "paid_invoices": by_payment["paid"].count(),
            "paid_amount": sum_by_currency(by_payment["paid"], "amount_paid"),
            "overdue_invoices": invoices.filter(status="overdue").count(),
            "outstanding_balance": sum_by_currency(invoices.filter(status__in=OPEN_INVOICE), "balance"),
            "overdue_balance": sum_by_currency(invoices.filter(status="overdue"), "balance"),
            "payments_received": sum_by_currency(payments.filter(status__in=COUNTED), "amount", "invoice__currency"),
        }
        labels, banks = {}, []
        if finance_services.sees_bank_balances(request.user):     # money in each bank: Finance role and Super Admin
            accounts = finance_services.with_balance(scope(BankAccount.objects.filter(active=True), "branch_id", ids))
            many_branches = ids is None or len(ids) > 1
            for acc in accounts.select_related("branch").order_by("branch__name", "name"):
                key = f"bank_{acc.id.hex}"
                kpis[key] = [{"currency": acc.currency, "amount": acc.balance}]
                labels[key] = f"{acc.name} · {acc.branch.name}" if many_branches else acc.name
                banks.append(acc)
        return {
            "kpis": kpis,
            "labels": labels,
            "invoices_by_status": fill(counts_by(invoices, "status"), Invoice.Status.choices),
            "payments": [{"status": r["status"], "currency": r["invoice__currency"],
                          "count": r["count"], "total": r["total"]} for r in by_pay],
            "reconciliation_status": fill(counts_by(payments, "status"), Payment.Status.choices),
            "drilldown": drilldown.finance(request, banks),
        }