"""
Where each dashboard card leads. One entry per KPI:

    {"path": "/finance/invoices",            # the React page
     "endpoint": "/invoices/",               # the list API behind it
     "params": {"status__in": "issued,..."}, # list filters; the page sends them unchanged to the endpoint
     "view": {"view": "list"},               # page-only state (a tab, the list view), never sent to the API
     "noun": "invoices",                     # for "View 23 invoices"
     "total": "balance"}                     # money and hours cards: the list total that equals the card

The list endpoints apply the same branch and role scoping as the dashboards, so for the same user the count of
the filtered list (or its total) equals the card. apps.reports.test_drilldown checks that for every card.
KPIs that are not counts or totals of a list (hours this week, leave left) have no entry and are not links.
"""
from functools import partial
from django.utils import timezone
from apps.finance.models import Invoice

OPEN_TASK = "todo,in_progress,review"
OPEN_INVOICE = "issued,partially_paid,overdue"
COUNTED_PAYMENT = "confirmed,reconciled"
OPEN_PIPELINE = "new,qualified,proposition"
NOT_CANCELLED_INVOICE = ",".join(s for s, _ in Invoice.Status.choices if s != "cancelled")
BILLED = ("issued", "partially_paid", "paid", "overdue")       # invoices that can be unpaid, partial or paid


def link(path, endpoint, noun, total=None, view=None, **params):
    return {"path": path, "endpoint": endpoint, "noun": noun, "total": total, "view": view or {},
            "params": {k: v for k, v in params.items() if v is not None}}


def with_branch(links, request):
    """The dashboard's branch selector carries over into every link."""
    branch = request.query_params.get("branch")
    if branch:
        for spec in links.values():
            spec["params"]["branch"] = branch
    return links


def today():
    return timezone.localdate().isoformat()


def employees(noun="employees", **p):
    return link("/hr/employees", "/employees/", noun, **p)


def invoices(noun="invoices", **p):
    return link("/finance/invoices", "/invoices/", noun, **p)


def payments_received():
    return link("/finance/payments", "/payments/", "payments", total="amount", status__in=COUNTED_PAYMENT)


def opportunities(noun="opportunities", **p):
    return link("/crm/opportunities", "/opportunities/", noun, view={"view": "list"}, **p)


def quotations(noun="quotations", **p):
    return link("/sales/quotations", "/quotes/", noun, **p)


def executive(request):
    return with_branch({
        "total_employees": employees(),
        "total_branches": link("/settings/branches", "/branches/", "branches"),
        "total_clients": link("/sales/customers", "/clients/", "customers"),
        "total_leads": link("/crm/leads", "/leads/", "leads"),
        "total_opportunities": opportunities(),
        "active_projects": link("/projects", "/projects/", "active projects", status="active"),
        "pending_quotations": quotations("quotations waiting for approval", status="pending_approval"),
        "total_invoices": invoices(status__in=NOT_CANCELLED_INVOICE),
        "outstanding_balance": invoices("unpaid invoices", total="balance", status__in=OPEN_INVOICE),
        "payments_received": payments_received(),
    }, request)


def hr(request):
    d = today()
    time_off = partial(link, "/hr/time-off", "/time-off/")
    applications = partial(link, "/hr/recruitment", "/recruitment-applications/", view={"tab": "pipeline"})
    return with_branch({
        "headcount": employees("active and on-leave employees", status__in="active,on_leave"),
        "present_today": employees("employees present today", present_on=d),
        "on_leave_today": time_off("time-off requests covering today", status="approved", active_on=d),
        "pending_time_off": time_off("pending time-off requests", status="pending"),
        "pending_expenses": link("/hr/expenses", "/expenses/", "expenses waiting for HR",
                                 status="submitted", project__isnull="true"),
        "total_employees": employees(),
        "active_employees": employees("active employees", status="active"),
        "recruitment_applications": applications("applications"),
        "hired_candidates": applications("hired candidates", stage="hired"),
    }, request)


def sales(request, team):
    leads = partial(link, "/crm/leads", "/leads/")
    links = {
        "leads": leads("leads"),
        "qualified_leads": leads("qualified leads", status="qualified"),
        "opportunities": opportunities(),
        "approved_opportunities": opportunities("approved opportunities", stage="approved"),
        "lost_opportunities": opportunities("lost opportunities", stage="lost"),
        "pipeline_value": opportunities("open opportunities", total="expected_revenue", stage__in=OPEN_PIPELINE),
        "quotations": quotations(),
        "pending_approvals": quotations("quotations waiting for approval", status="pending_approval"),
        "confirmed_orders": link("/sales/orders", "/sales-orders/", "orders"),
        "orders_value": link("/sales/orders", "/sales-orders/", "orders", total="total"),
        "my_activities_due_today": opportunities("opportunities with my activity due today",
                                                 activity_due="today", activity_mine="true"),
        "my_activities_overdue": opportunities("opportunities with my overdue activity",
                                               activity_due="overdue", activity_mine="true"),
    }
    if team:
        links["quotations_to_confirm"] = quotations("quotations to confirm", to_confirm="true")
    return with_branch(links, request)


def projects(request, employees=()):
    mine = {} if request.user.is_super_admin else {"managed_by_me": "true"}   # a PM's dashboard covers their projects
    projects_ = partial(link, "/projects", "/projects/", **mine)
    tasks = partial(link, "/tasks", "/tasks/", **mine)
    top = partial(tasks, parent__isnull="true")
    sheets = partial(link, "/timesheets", "/timesheets/", **mine)
    links = {
        "projects_to_plan": link("/projects", "/projects/", "projects to plan", status="to_plan"),
        "active_projects": projects_("active projects", status="active"),
        "completed_projects": projects_("completed projects", status="completed"),
        "total_tasks": top("tasks"),
        "tasks_to_do": top("tasks to do", status="todo"),
        "tasks_in_progress": top("tasks in progress", status="in_progress"),
        "tasks_in_review": top("tasks in review", status="review"),
        "tasks_done": top("tasks done", status="completed"),
        "overdue_tasks": tasks("overdue tasks", overdue="true"),
        "pending_timesheets": sheets("timesheets waiting for approval", status="submitted"),
        "approved_timesheets": sheets("approved timesheets", status="approved"),
        "approved_hours": sheets("approved timesheets", total="hours", status="approved"),
    }
    for emp_id in employees:
        links[f"employee_{emp_id.hex}"] = tasks("open tasks", assigned_employee=str(emp_id), status__in=OPEN_TASK)
    return with_branch(links, request)


def finance(request, banks=()):
    orders = partial(link, "/finance/orders", "/finance-orders/", "orders to invoice", status="to_invoice")
    billed = partial(invoices, status__in=",".join(BILLED))
    links = {
        "orders_to_invoice": orders(),
        "orders_to_invoice_value": orders(total="total"),
        "total_invoices": invoices(status__in=NOT_CANCELLED_INVOICE),
        "unpaid_invoices": billed("unpaid invoices", payment_status="unpaid"),
        "unpaid_amount": billed("unpaid invoices", total="balance", payment_status="unpaid"),
        "partial_invoices": billed("partially paid invoices", payment_status="partial"),
        "partial_balance": billed("partially paid invoices", total="balance", payment_status="partial"),
        "paid_invoices": billed("paid invoices", payment_status="paid"),
        "paid_amount": billed("paid invoices", total="amount_paid", payment_status="paid"),
        "overdue_invoices": invoices("overdue invoices", status="overdue"),
        "outstanding_balance": invoices("unpaid invoices", total="balance", status__in=OPEN_INVOICE),
        "overdue_balance": invoices("overdue invoices", total="balance", status="overdue"),
        "payments_received": payments_received(),
    }
    for acc in banks:                                      # one card per bank: its balance, on the Accounts screen
        links[f"bank_{acc.id.hex}"] = link("/finance/accounts", "/bank-accounts/", "bank account",
                                           total="balance", id=str(acc.id))
    return with_branch(links, request)


def me(request):
    tasks = partial(link, "/my/tasks", "/tasks/", mine="true")
    return {
        "open_tasks": tasks("open tasks", status__in=OPEN_TASK),
        "overdue_tasks": tasks("overdue tasks", overdue="true"),
        "pending_expenses": link("/me/expenses", "/expenses/", "submitted expenses", mine="true", status="submitted"),
    }
