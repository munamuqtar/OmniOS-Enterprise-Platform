"""HR business rules: employee logins, attendance, time off, expenses and payroll.

Every change runs in a transaction. Audit entries come from the audit signals on the same saves;
notifications are created in the same transaction."""
import calendar
import datetime
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from apps.access_control.models import Role
from apps.accounts.models import User, UserBranch, UserRole
from apps.accounts.passwords import validate_employee_password, validate_password_set_by_admin
from apps.core.money import money
from apps.notifications import events
from .models import Attendance, Employee, Expense, Payslip, TimeOffRequest

ZERO = Decimal("0")
LATE_GRACE = datetime.timedelta(minutes=5)
# Yearly days per type. None = no limit (unpaid leave is deducted from pay instead).
ENTITLEMENT = {"annual": Decimal("21"), "sick": Decimal("10"), "other": Decimal("5"), "unpaid": None}
ACTIVE_TIME_OFF = ("pending", "approved")


def _roles(user):
    return user.role_codes


def is_hr(user):
    return user.is_super_admin or "hr" in _roles(user)


def is_finance(user):
    return user.is_super_admin or "finance" in _roles(user)


def in_branch(user, branch_id):
    return user.is_super_admin or branch_id in user.branch_ids()


def employee_of(user):
    emp = getattr(user, "employee_profile", None)
    if emp is None:
        raise ValidationError({"employee": ["Your account is not linked to an employee profile. Ask HR to link it."]})
    return emp


# ---------------------------------------------------------------- employees and logins

def _field_errors(exc):
    return list(exc.messages)


@transaction.atomic
def create_employee_with_login(data, username, password, actor):
    """The employee and their login are created together, or not at all."""
    data = {k: v for k, v in data.items() if k != "user"}
    errors = {}
    if User.objects.filter(username__iexact=username).exists():
        errors["username"] = ["This username is already taken."]
    if User.objects.filter(email__iexact=data["email"]).exists():
        errors["email"] = ["A user account with this email already exists."]
    try:
        validate_employee_password(password)        # the login gets the Employee role only: the simple rule
    except DjangoValidationError as exc:
        errors["password"] = _field_errors(exc)
    if errors:
        raise ValidationError(errors)
    user = User.objects.create_user(username=username, email=data["email"], password=password,
                                    first_name=data.get("first_name", ""), last_name=data.get("last_name", ""))
    UserRole.objects.create(user=user, role=Role.objects.get_or_create(code="employee", defaults={"name": "Employee"})[0])
    UserBranch.objects.create(user=user, branch=data["branch"])
    if not data.get("employee_number"):
        data["employee_number"] = "EMP-" + uuid.uuid4().hex[:6].upper()
    try:
        with transaction.atomic():
            return Employee.objects.create(user=user, **data)
    except IntegrityError:
        raise ValidationError({"email": ["An employee with this email already exists."]})


def _check_account_manager(employee, actor):
    """HR manages the logins of plain employees in its branches. Other accounts belong to the Super Admin."""
    if not employee.user_id:
        raise ValidationError({"user": ["This employee has no login account."]})
    if actor.is_super_admin:
        return
    if not ("hr" in _roles(actor) and in_branch(actor, employee.branch_id)):
        raise PermissionDenied("Only HR of this branch can manage this login.")
    if _roles(employee.user) - {"employee"}:
        raise PermissionDenied("This login has more than the Employee role. Ask a Super Admin to change it.")
    if employee.user_id == actor.id:
        raise PermissionDenied("You cannot change your own login here.")


@transaction.atomic
def reset_password(employee, password, actor):
    _check_account_manager(employee, actor)
    user = User.objects.select_for_update().get(pk=employee.user_id)
    try:                                            # simple rule for Employee logins, strong for any other role
        validate_password_set_by_admin(password, user.role_codes, user=user, own_account=user.pk == actor.pk)
    except DjangoValidationError as exc:
        raise ValidationError({"password": _field_errors(exc)})
    user.set_password(password)
    user.save()
    return user


@transaction.atomic
def set_account_active(employee, active, actor):
    _check_account_manager(employee, actor)
    user = User.objects.select_for_update().get(pk=employee.user_id)
    user.is_active = active
    user.save(update_fields=["is_active", "updated_at"])
    return user


# ---------------------------------------------------------------- working days

def is_working_day(employee, day):
    return day.weekday() in (employee.working_days or [])


def working_days_between(employee, start, end):
    n, day = 0, start
    while day <= end:
        n += is_working_day(employee, day)
        day += datetime.timedelta(days=1)
    return n


def approved_leave_on(employee, day):
    return TimeOffRequest.objects.filter(employee=employee, status="approved",
                                         start_date__lte=day, end_date__gte=day).exists()


# ---------------------------------------------------------------- attendance

@transaction.atomic
def check_in(user):
    emp = Employee.objects.select_for_update().get(pk=employee_of(user).pk)     # one check-in at a time
    if emp.status != "active":
        raise ValidationError({"employee": [f"An employee who is {emp.get_status_display().lower()} cannot check in."]})
    if Attendance.objects.filter(employee=emp, check_out__isnull=True).exists():
        raise ValidationError({"check_in": ["You are already checked in. Check out first."]})
    now = timezone.localtime()
    today = now.date()
    on_leave = approved_leave_on(emp, today)
    start = datetime.datetime.combine(today, emp.work_start, tzinfo=now.tzinfo)
    late = not on_leave and is_working_day(emp, today) and now > start + LATE_GRACE
    return Attendance.objects.create(employee=emp, date=today, check_in=now, is_late=late, on_leave=on_leave)


@transaction.atomic
def check_out(user):
    emp = employee_of(user)
    record = Attendance.objects.select_for_update().filter(employee=emp, check_out__isnull=True).first()
    if record is None:
        raise ValidationError({"check_out": ["You are not checked in."]})
    now = timezone.localtime()
    record.check_out = now
    record.worked_hours = money(Decimal((now - record.check_in).total_seconds()) / Decimal(3600))
    end = datetime.datetime.combine(record.date, emp.work_end, tzinfo=now.tzinfo)
    record.left_early = not record.on_leave and is_working_day(emp, record.date) and now < end
    record.save()
    return record


def monthly_summary(employees, year, month):
    """Per employee: days present, hours, late and early counts, leave days and days absent (so far)."""
    first = datetime.date(year, month, 1)
    last = datetime.date(year, month, calendar.monthrange(year, month)[1])
    until = min(last, timezone.localdate())
    rows = []
    for emp in employees:
        records = list(Attendance.objects.filter(employee=emp, date__range=(first, last)))
        leaves = list(TimeOffRequest.objects.filter(employee=emp, status="approved",
                                                    start_date__lte=last, end_date__gte=first))
        present = {r.date for r in records}
        leave_days = {first + datetime.timedelta(days=i) for i in range((last - first).days + 1)
                      if any(l.start_date <= first + datetime.timedelta(days=i) <= l.end_date for l in leaves)}
        leave_days = {d for d in leave_days if is_working_day(emp, d)}
        expected = [first + datetime.timedelta(days=i) for i in range((until - first).days + 1)] if until >= first else []
        absent = [d for d in expected if is_working_day(emp, d) and d not in present and d not in leave_days]
        rows.append({
            "employee": emp.id, "employee_number": emp.employee_number, "name": f"{emp.first_name} {emp.last_name}",
            "branch": emp.branch.name, "days_present": len(present),
            "worked_hours": money(sum((r.worked_hours for r in records), ZERO)),
            "late": sum(r.is_late for r in records), "left_early": sum(r.left_early for r in records),
            "leave_days": len(leave_days), "absent_days": len(absent),
            "working_days": working_days_between(emp, first, last),
        })
    return rows


# ---------------------------------------------------------------- time off

def _check_overlap(emp, start, end, exclude=None, statuses=ACTIVE_TIME_OFF):
    qs = TimeOffRequest.objects.filter(employee=emp, status__in=statuses, start_date__lte=end, end_date__gte=start)
    if exclude is not None:
        qs = qs.exclude(pk=exclude.pk)
    clash = qs.first()
    if clash:
        raise ValidationError({"start_date": [
            f"These dates overlap your {clash.get_status_display().lower()} {clash.get_type_display().lower()} "
            f"leave from {clash.start_date} to {clash.end_date}."]})


@transaction.atomic
def request_time_off(user, type, start_date, end_date, reason):
    emp = Employee.objects.select_for_update().get(pk=employee_of(user).pk)
    if end_date < start_date:
        raise ValidationError({"end_date": ["The end date cannot be before the start date."]})
    if not (reason or "").strip():
        raise ValidationError({"reason": ["Give a reason for the request."]})
    days = working_days_between(emp, start_date, end_date)
    if days == 0:
        raise ValidationError({"start_date": ["These dates contain no working days."]})
    _check_overlap(emp, start_date, end_date)
    limit = ENTITLEMENT[type]
    if limit is not None:
        used = balance(emp, start_date.year)[type]
        if used["used"] + used["pending"] + days > limit:
            raise ValidationError({"type": [f"Not enough {type} leave left: {used['remaining']} day(s) remaining."]})
    req = TimeOffRequest.objects.create(employee=emp, type=type, start_date=start_date, end_date=end_date,
                                        days=days, reason=reason.strip())
    events.time_off_requested(req, user)
    return req


def _check_time_off_approver(req, user):
    emp = req.employee
    if emp.user_id == user.id:
        raise PermissionDenied("You cannot decide on your own time off.")
    if user.is_super_admin:
        return
    hr_here = "hr" in _roles(user) and in_branch(user, emp.branch_id)
    if not (hr_here or emp.branch.manager_id == user.id):
        raise PermissionDenied("Only HR or the branch manager can decide on this request.")


@transaction.atomic
def decide_time_off(req, user, approve, reason=""):
    req = TimeOffRequest.objects.select_for_update().select_related("employee__branch").get(pk=req.pk)
    if req.status != "pending":
        raise ValidationError({"status": [f"This request is already {req.get_status_display().lower()}."]})
    _check_time_off_approver(req, user)
    if not approve and not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to reject a request."]})
    if approve:
        _check_overlap(req.employee, req.start_date, req.end_date, exclude=req, statuses=("approved",))
    req.status = "approved" if approve else "rejected"
    req.decided_by, req.decided_at, req.decision_reason = user, timezone.now(), (reason or "").strip()
    req.save()
    if approve:      # attendance already recorded on those days no longer shows late or early warnings
        Attendance.objects.filter(employee=req.employee, date__range=(req.start_date, req.end_date)) \
                          .update(on_leave=True, is_late=False, left_early=False)
    events.time_off_decided(req, user)
    return req


@transaction.atomic
def cancel_time_off(req, user):
    req = TimeOffRequest.objects.select_for_update().get(pk=req.pk)
    if req.employee.user_id != user.id:
        raise PermissionDenied("You can only cancel your own requests.")
    if req.status != "pending":
        raise ValidationError({"status": ["Only pending requests can be cancelled."]})
    req.status = "cancelled"
    req.save()
    return req


def balance(emp, year=None):
    year = year or timezone.localdate().year
    rows = TimeOffRequest.objects.filter(employee=emp, start_date__year=year, status__in=ACTIVE_TIME_OFF) \
                                 .values("type", "status").annotate(d=Sum("days"))
    out = {}
    for t, _ in TimeOffRequest.Type.choices:
        used = sum((r["d"] for r in rows if r["type"] == t and r["status"] == "approved"), ZERO)
        pending = sum((r["d"] for r in rows if r["type"] == t and r["status"] == "pending"), ZERO)
        limit = ENTITLEMENT[t]
        out[t] = {"entitlement": limit, "used": used, "pending": pending,
                  "remaining": None if limit is None else max(limit - used - pending, ZERO)}
    return out


# ---------------------------------------------------------------- expenses

def check_expense_project(emp, project):
    if project is None:
        return
    if project.branch_id != emp.branch_id:
        raise ValidationError({"project": ["The project belongs to another branch."]})
    if not project.members.filter(employee=emp).exists():
        raise ValidationError({"project": ["You are not a member of this project."]})


@transaction.atomic
def submit_expense(expense, user):
    exp = Expense.objects.select_for_update().get(pk=expense.pk)
    if exp.employee.user_id != user.id:
        raise PermissionDenied("You can only submit your own expenses.")
    if exp.status not in ("draft", "rejected"):
        raise ValidationError({"status": [f"A {exp.get_status_display().lower()} expense cannot be submitted."]})
    exp.status, exp.submitted_at, exp.reject_reason = "submitted", timezone.now(), ""
    exp.save()
    events.expense_submitted(exp, user)
    return exp


def expense_approver_ok(exp, user):
    """The project's manager approves project expenses; HR of the branch approves the others."""
    if user.is_super_admin:
        return True
    if exp.project_id:
        return exp.project.manager_id == user.id
    return "hr" in _roles(user) and in_branch(user, exp.employee.branch_id)


@transaction.atomic
def decide_expense(expense, user, approve, reason=""):
    exp = Expense.objects.select_for_update(of=("self",)).select_related("employee", "project").get(pk=expense.pk)
    if exp.status != "submitted":
        raise ValidationError({"status": ["Only submitted expenses can be approved or rejected."]})
    if exp.employee.user_id == user.id:
        raise PermissionDenied("You cannot approve your own expense.")
    if not expense_approver_ok(exp, user):
        who = "the project's manager" if exp.project_id else "HR of the employee's branch"
        raise PermissionDenied(f"Only {who} can decide on this expense.")
    if not approve and not (reason or "").strip():
        raise ValidationError({"reason": ["A reason is required to reject an expense."]})
    exp.status = "approved" if approve else "rejected"
    exp.decided_by, exp.decided_at, exp.reject_reason = user, timezone.now(), "" if approve else reason.strip()
    exp.save()
    events.expense_decided(exp, user)
    return exp


@transaction.atomic
def reimburse_expense(expense, user, reference=""):
    exp = Expense.objects.select_for_update().select_related("employee").get(pk=expense.pk)
    if not (is_finance(user) and in_branch(user, exp.employee.branch_id)):
        raise PermissionDenied("Only Finance of the employee's branch can reimburse expenses.")
    if exp.status != "approved":
        raise ValidationError({"status": ["Only approved expenses can be reimbursed."]})
    exp.status, exp.reimbursed_by, exp.reimbursed_at = "reimbursed", user, timezone.now()
    exp.reimbursement_reference = (reference or "").strip() or f"SIM-EXP-{uuid.uuid4().hex[:8].upper()}"
    exp.save()
    events.expense_reimbursed(exp, user)
    return exp


# ---------------------------------------------------------------- payroll

def month_bounds(period):
    first = period.replace(day=1)
    return first, first.replace(day=calendar.monthrange(first.year, first.month)[1])


def unpaid_leave_days(emp, first, last):
    days = 0
    for req in TimeOffRequest.objects.filter(employee=emp, type="unpaid", status="approved",
                                             start_date__lte=last, end_date__gte=first):
        days += working_days_between(emp, max(req.start_date, first), min(req.end_date, last))
    return Decimal(days)


def _compute(slip):
    emp = slip.employee
    first, last = month_bounds(slip.period)
    slip.working_days = working_days_between(emp, first, last)
    slip.unpaid_leave_days = unpaid_leave_days(emp, first, last)
    daily = slip.base_salary / slip.working_days if slip.working_days else ZERO
    slip.unpaid_leave_deduction = min(money(daily * slip.unpaid_leave_days), slip.base_salary)
    slip.net_pay = money(slip.base_salary + slip.allowances - slip.deductions - slip.unpaid_leave_deduction)
    if slip.net_pay < 0:
        raise ValidationError({"deductions": ["Deductions cannot be more than the pay."]})


def _check_payroll_hr(emp, user):
    if not (is_hr(user) and in_branch(user, emp.branch_id)):
        raise PermissionDenied("Only HR of the employee's branch manages payslips.")


@transaction.atomic
def generate_payslip(employee, period, user, allowances=ZERO, deductions=ZERO, notes=""):
    _check_payroll_hr(employee, user)
    first, _ = month_bounds(period)
    if employee.hire_date > month_bounds(first)[1]:
        raise ValidationError({"period": ["The employee was hired after this month."]})
    if Payslip.objects.filter(employee=employee, period=first).exists():
        raise ValidationError({"period": [f"{employee.first_name} already has a payslip for {first:%B %Y}."]})
    slip = Payslip(employee=employee, period=first, currency=employee.salary_currency, base_salary=employee.salary,
                   allowances=allowances, deductions=deductions, notes=notes, created_by=user)
    _compute(slip)
    try:
        with transaction.atomic():
            slip.save()
    except IntegrityError:                         # a parallel request created it first
        raise ValidationError({"period": [f"{employee.first_name} already has a payslip for {first:%B %Y}."]})
    return slip


@transaction.atomic
def generate_for_month(employees, period, user):
    created, skipped = [], []
    first, _ = month_bounds(period)
    for emp in employees:
        if Payslip.objects.filter(employee=emp, period=first).exists() or emp.hire_date > month_bounds(first)[1]:
            skipped.append(emp)
            continue
        created.append(generate_payslip(emp, first, user))
    return created, skipped


@transaction.atomic
def update_payslip(slip, user, **fields):
    slip = Payslip.objects.select_for_update().select_related("employee").get(pk=slip.pk)
    _check_payroll_hr(slip.employee, user)
    if slip.status != "draft":
        raise ValidationError({"status": ["Only draft payslips can be changed."]})
    for k in ("allowances", "deductions", "notes"):
        if k in fields:
            setattr(slip, k, fields[k])
    slip.base_salary = slip.employee.salary            # recalculated from the current salary and leave
    _compute(slip)
    slip.save()
    return slip


@transaction.atomic
def confirm_payslip(slip, user):
    slip = Payslip.objects.select_for_update().select_related("employee").get(pk=slip.pk)
    _check_payroll_hr(slip.employee, user)
    if slip.status != "draft":
        raise ValidationError({"status": ["Only draft payslips can be confirmed."]})
    _compute(slip)                                     # leave approved since the draft is included
    slip.status, slip.confirmed_by, slip.confirmed_at = "confirmed", user, timezone.now()
    slip.save()
    events.payslip_confirmed(slip, user)
    return slip


@transaction.atomic
def pay_payslip(slip, user, reference=""):
    """Simulated payment: no money moves, but the status, reference, audit entry and notification are real."""
    slip = Payslip.objects.select_for_update().select_related("employee").get(pk=slip.pk)
    if not (is_finance(user) and in_branch(user, slip.employee.branch_id)):
        raise PermissionDenied("Only Finance of the employee's branch can pay payslips.")
    if slip.status != "confirmed":
        raise ValidationError({"status": ["Only confirmed payslips can be paid."]})
    slip.status, slip.paid_by, slip.paid_at = "paid", user, timezone.now()
    slip.payment_reference = (reference or "").strip() or f"SIM-PAY-{uuid.uuid4().hex[:8].upper()}"
    slip.save()
    events.payslip_paid(slip, user)
    return slip


def hours_this_week(emp):
    today = timezone.localdate()
    monday = today - datetime.timedelta(days=today.weekday())
    att = Attendance.objects.filter(employee=emp, date__range=(monday, today)).aggregate(h=Sum("worked_hours"))["h"]
    from apps.timesheets.models import Timesheet
    ts = Timesheet.objects.filter(employee=emp, work_date__range=(monday, today)).exclude(status="rejected") \
                          .aggregate(h=Sum("hours"))["h"]
    return money(att or ZERO), money(ts or ZERO)


def has_active_leave_query(day):
    return Q(time_off__status="approved", time_off__start_date__lte=day, time_off__end_date__gte=day)
