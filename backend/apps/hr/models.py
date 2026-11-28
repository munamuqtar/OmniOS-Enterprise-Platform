import datetime
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import models
from apps.organizations.models import TimeStampedModel, Organization
from apps.branches.models import Branch

class Department(TimeStampedModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="departments")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30)
    description = models.TextField(blank=True)

    class Meta:
        unique_together = ("organization", "code")

    def __str__(self):
        return self.name

def default_working_days():
    return [0, 1, 2, 3, 4]        # Monday to Friday (Python weekday numbers)


class Employee(TimeStampedModel):
    class WorkDepartment(models.TextChoices):
        """Where the person works. It decides what an Employee login may do (Sales, Finance or Project work)."""
        SALES = "sales", "Sales"
        FINANCE = "finance", "Finance"
        PROJECT = "project", "Project"
        HR = "hr", "HR"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        ON_LEAVE = "on_leave", "On Leave"
        SUSPENDED = "suspended", "Suspended"
        TERMINATED = "terminated", "Terminated"

    user = models.OneToOneField("accounts.User", null=True, blank=True,
                                on_delete=models.SET_NULL, related_name="employee_profile")
    employee_number = models.CharField(max_length=30, unique=True)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=30, blank=True)
    address = models.TextField(blank=True)
    department = models.ForeignKey(Department, null=True, blank=True,
                                   on_delete=models.PROTECT, related_name="employees")
    branch = models.ForeignKey(Branch, on_delete=models.PROTECT, related_name="employees")
    position = models.CharField(max_length=150, blank=True)
    work_department = models.CharField(max_length=10, choices=WorkDepartment.choices, default=WorkDepartment.OTHER)
    hire_date = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)

    # payroll (visible only to HR, Finance, Super Admin and the employee)
    salary = models.DecimalField(max_digits=12, decimal_places=2, default=0)     # monthly
    salary_currency = models.CharField(max_length=3, default="USD")
    # working schedule, used for late and early flags and for working-day counts
    work_start = models.TimeField(default=datetime.time(8, 0))
    work_end = models.TimeField(default=datetime.time(16, 0))
    hours_per_day = models.DecimalField(max_digits=4, decimal_places=2, default=8)
    working_days = models.JSONField(default=default_working_days)

    class Meta:
        indexes = [models.Index(fields=["branch", "status"]), models.Index(fields=["branch", "work_department"])]

    def __str__(self):
        return f"{self.employee_number} - {self.first_name} {self.last_name}"

# ---------------------------------------------------------------- attendance

class Attendance(TimeStampedModel):
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="attendance")
    date = models.DateField()
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)
    worked_hours = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    is_late = models.BooleanField(default=False)
    left_early = models.BooleanField(default=False)
    on_leave = models.BooleanField(default=False)          # approved time off that day: no late/early warnings

    class Meta:
        ordering = ["-date", "-check_in"]
        indexes = [models.Index(fields=["employee", "date"])]
        constraints = [models.UniqueConstraint(fields=["employee"], condition=models.Q(check_out__isnull=True),
                                               name="one_open_attendance_per_employee")]

    def __str__(self):
        return f"{self.employee.employee_number} {self.date}"


# ---------------------------------------------------------------- time off

class TimeOffRequest(TimeStampedModel):
    class Type(models.TextChoices):
        ANNUAL = "annual", "Annual"
        SICK = "sick", "Sick"
        UNPAID = "unpaid", "Unpaid"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="time_off")
    type = models.CharField(max_length=10, choices=Type.choices)
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.DecimalField(max_digits=5, decimal_places=1, default=0)     # working days in the range
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-start_date"]
        indexes = [models.Index(fields=["employee", "status"]), models.Index(fields=["start_date", "end_date"])]

    def __str__(self):
        return f"{self.employee.employee_number} {self.type} {self.start_date}..{self.end_date}"


# ---------------------------------------------------------------- expenses

RECEIPT_TYPES = ["pdf", "png", "jpg", "jpeg", "webp"]
RECEIPT_MAX_MB = 2                 # same limit as the company logo


def validate_receipt_size(f):
    if f.size > RECEIPT_MAX_MB * 1024 * 1024:
        raise ValidationError(f"The receipt must be {RECEIPT_MAX_MB} MB or smaller.")


class Expense(TimeStampedModel):
    class Category(models.TextChoices):
        TRAVEL = "travel", "Travel"
        TRANSPORT = "transport", "Local transport"
        MEALS = "meals", "Meals"
        ACCOMMODATION = "accommodation", "Accommodation"
        SUPPLIES = "supplies", "Supplies"
        OTHER = "other", "Other"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        REIMBURSED = "reimbursed", "Reimbursed"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="expenses")
    date = models.DateField()
    category = models.CharField(max_length=14, choices=Category.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="USD")
    description = models.CharField(max_length=255)
    receipt = models.FileField(upload_to="receipts/%Y/%m/", null=True, blank=True,
                               validators=[FileExtensionValidator(RECEIPT_TYPES), validate_receipt_size])
    project = models.ForeignKey("projects.Project", null=True, blank=True, on_delete=models.PROTECT, related_name="expenses")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    reject_reason = models.TextField(blank=True)
    reimbursed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reimbursed_at = models.DateTimeField(null=True, blank=True)
    reimbursement_reference = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-date", "-created_at"]
        indexes = [models.Index(fields=["employee", "status"]), models.Index(fields=["project", "status"])]

    def __str__(self):
        return f"{self.employee.employee_number} {self.amount} {self.currency} {self.date}"


# ---------------------------------------------------------------- payroll

class Payslip(TimeStampedModel):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        CONFIRMED = "confirmed", "Confirmed"
        PAID = "paid", "Paid"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="payslips")
    period = models.DateField()                       # first day of the month
    currency = models.CharField(max_length=3, default="USD")
    base_salary = models.DecimalField(max_digits=12, decimal_places=2)
    allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    working_days = models.PositiveSmallIntegerField(default=0)
    unpaid_leave_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    unpaid_leave_deduction = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    net_pay = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey("accounts.User", null=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    confirmed_at = models.DateTimeField(null=True, blank=True)
    paid_by = models.ForeignKey("accounts.User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    paid_at = models.DateTimeField(null=True, blank=True)
    payment_reference = models.CharField(max_length=60, blank=True)

    class Meta:
        ordering = ["-period", "employee__employee_number"]
        indexes = [models.Index(fields=["period", "status"])]
        constraints = [models.UniqueConstraint(fields=["employee", "period"], name="one_payslip_per_employee_per_month")]

    def __str__(self):
        return f"{self.employee.employee_number} {self.period:%Y-%m}"
