from apps.accounts.models import User
from .services import notify

def _super_admins():
    return User.objects.filter(is_active=True, roles__code="super_admin").distinct()

def _finance_users(branch_id):
    return User.objects.filter(is_active=True, roles__code="finance", branches__id=branch_id).distinct()

def _role_users(role, branch_id):
    return User.objects.filter(is_active=True, roles__code=role, branches__id=branch_id).distinct()

def lead_assigned(lead, actor):
    notify([lead.owner], "lead_assigned", "New lead assigned to you",
           f"Lead '{lead.name}' was assigned to you.", actor, lead, lead.branch_id)

def quote_submitted(quote, actor):
    """To the branch's Sales Managers, or only to Super Admins when a Sales Manager submits their own."""
    author = quote.salesperson or quote.created_by
    managers = [] if author is not None and "sales_manager" in author.role_codes else list(_role_users("sales_manager", quote.branch_id))
    notify([*managers, *_super_admins()], "quote_submitted",
           f"Quotation {quote.quote_number} needs approval",
           f"Total {quote.total} {quote.currency}.", actor, quote, quote.branch_id)

def quote_decided(quote, actor, approved, reason=""):
    kind = "quote_approved" if approved else "quote_rejected"
    msg = "Your quotation was approved." if approved else f"Your quotation was rejected: {reason}"
    notify([quote.created_by], kind, f"Quotation {quote.quote_number} {'approved' if approved else 'rejected'}",
           msg, actor, quote, quote.branch_id)

def project_manager_assigned(project, actor):
    notify([project.manager], "project_assigned", f"You manage project {project.project_code}",
           f"{project.name} was assigned to you as project manager.", actor, project, project.branch_id)

def project_member_added(project, employee, actor):
    notify([employee.user], "project_assigned", f"You were added to project {project.project_code}",
           f"You are now a member of {project.name}.", actor, project, project.branch_id)

def _when(task):
    from django.utils import timezone
    if task.deadline is None:
        return str(task.due_date)
    return timezone.localtime(task.deadline).strftime("%b %d, %Y %H:%M").replace(" 0", " ")


def task_assigned(task, actor):
    if task.assigned_employee:
        notify([task.assigned_employee.user], "task_assigned", f"New task: {task.title}",
               f"Deadline {_when(task)} on project {task.project.project_code}"
               f"{f' ({task.stage.name})' if task.stage_id else ''}.", actor, task, task.project.branch_id)

def timesheet_submitted(ts, actor):
    notify([ts.project.manager], "timesheet_submitted", "Timesheet waiting for review",
           f"{ts.employee.first_name} {ts.employee.last_name} submitted {ts.hours}h for {ts.work_date}.",
           actor, ts, ts.project.branch_id)

def timesheet_reviewed(ts, actor, approved, reason=""):
    kind = "timesheet_approved" if approved else "timesheet_rejected"
    msg = f"Your timesheet for {ts.work_date} was approved." if approved else \
          f"Your timesheet for {ts.work_date} was rejected: {reason}"
    notify([ts.employee.user], kind, f"Timesheet {'approved' if approved else 'rejected'}",
           msg, actor, ts, ts.project.branch_id)

def invoice_issued(inv, actor):
    notify([inv.project.manager, inv.created_by], "invoice_issued", f"Invoice {inv.invoice_number} issued",
           f"Total {inv.total} {inv.currency}, due {inv.due_date}.", actor, inv, inv.branch_id)

def payment_recorded(payment, actor):
    inv = payment.invoice
    notify([inv.created_by, *_finance_users(inv.branch_id)], "payment_recorded",
           f"Payment {payment.payment_number} recorded",
           f"{payment.amount} {inv.currency} on invoice {inv.invoice_number}.", actor, payment, inv.branch_id)

def order_handed_over(order, project, finance_order, actor):
    notify(_role_users("project_manager", order.branch_id), "project_handover",
           f"New project to plan: {project.project_code}",
           f"Quotation {order.quote.quote_number} was confirmed for {order.client.name}. "
           f"Plan project {project.name} from the hand-over list: set its planned start and end dates.",
           actor, project, order.branch_id)
    notify(_finance_users(order.branch_id), "order_to_invoice", f"Order {finance_order.number} is ready to invoice",
           f"Total {order.total} {order.currency} for {order.client.name}.", actor, finance_order, order.branch_id)


# ---- HR ----

def _hr_users(branch_id):
    return _role_users("hr", branch_id)


def time_off_requested(req, actor):
    emp = req.employee
    notify([*_hr_users(emp.branch_id), emp.branch.manager], "time_off_requested",
           f"Time off request from {emp.first_name} {emp.last_name}",
           f"{req.get_type_display()} leave, {req.start_date} to {req.end_date} ({req.days} day(s)).", actor, req, emp.branch_id)


def time_off_decided(req, actor):
    verb = "approved" if req.status == "approved" else "rejected"
    msg = f"{req.get_type_display()} leave from {req.start_date} to {req.end_date} was {verb}."
    if req.decision_reason:
        msg += f" {req.decision_reason}"
    notify([req.employee.user], "time_off_decided", f"Time off {verb}", msg, actor, req, req.employee.branch_id)


def expense_submitted(exp, actor):
    emp = exp.employee
    who = [exp.project.manager] if exp.project_id else list(_hr_users(emp.branch_id))
    notify(who, "expense_submitted", f"Expense to approve: {exp.amount} {exp.currency}",
           f"{emp.first_name} {emp.last_name}: {exp.description}", actor, exp, emp.branch_id)


def expense_decided(exp, actor):
    emp = exp.employee
    verb = "approved" if exp.status == "approved" else "rejected"
    msg = f"{exp.description} ({exp.amount} {exp.currency}) was {verb}."
    if exp.reject_reason:
        msg += f" Reason: {exp.reject_reason}"
    notify([emp.user], "expense_decided", f"Expense {verb}", msg, actor, exp, emp.branch_id)
    if exp.status == "approved":
        notify(_finance_users(emp.branch_id), "expense_decided", "Expense ready to reimburse",
               f"{emp.first_name} {emp.last_name}: {exp.amount} {exp.currency}.", actor, exp, emp.branch_id)


def expense_reimbursed(exp, actor):
    notify([exp.employee.user], "expense_reimbursed", "Expense reimbursed",
           f"{exp.amount} {exp.currency} for {exp.description}, reference {exp.reimbursement_reference}.",
           actor, exp, exp.employee.branch_id)


def payslip_confirmed(slip, actor):
    emp = slip.employee
    notify(_finance_users(emp.branch_id), "payslip_confirmed", f"Payslip ready to pay: {emp.first_name} {emp.last_name}",
           f"{slip.period:%B %Y}, net {slip.net_pay} {slip.currency}.", actor, slip, emp.branch_id)


def payslip_paid(slip, actor):
    notify([slip.employee.user], "payslip_paid", f"Your payslip for {slip.period:%B %Y} was paid",
           f"Net pay {slip.net_pay} {slip.currency}, reference {slip.payment_reference}.", actor, slip,
           slip.employee.branch_id)
