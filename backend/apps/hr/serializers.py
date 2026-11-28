import datetime
import uuid
from rest_framework import serializers
from apps.core.serializers import BranchValidationMixin, DefaultOrganizationMixin
from .models import Attendance, Department, Employee, Expense, Payslip, TimeOffRequest
from . import services

SALARY_FIELDS = ("salary", "salary_currency")


def can_see_salary(user, employee):
    return user.is_super_admin or bool(user.role_codes & {"hr", "finance"}) or employee.user_id == user.id


class DepartmentSerializer(DefaultOrganizationMixin, serializers.ModelSerializer):
    class Meta:
        model = Department
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"organization": {"required": False}}


class EmployeeSerializer(BranchValidationMixin, serializers.ModelSerializer):
    department_name = serializers.CharField(source="department.name", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)
    user_name = serializers.SerializerMethodField()
    account_active = serializers.SerializerMethodField()
    full_name = serializers.CharField(write_only=True, required=False, allow_blank=True)
    work_department = serializers.ChoiceField(choices=Employee.WorkDepartment.choices, required=False,
                                              error_messages={"invalid_choice": "Pick Sales, Finance, Project, HR or Other."})
    work_department_label = serializers.CharField(source="get_work_department_display", read_only=True)
    # The login created with the employee. The password is never returned.
    username = serializers.CharField(write_only=True, required=False, max_length=150)
    password = serializers.CharField(write_only=True, required=False, style={"input_type": "password"})

    class Meta:
        model = Employee
        fields = "__all__"
        read_only_fields = ["id", "created_at", "updated_at"]
        extra_kwargs = {"employee_number": {"required": False}, "first_name": {"required": False},
                        "last_name": {"required": False}}

    def get_user_name(self, obj):
        return obj.user.username if obj.user else None

    def get_account_active(self, obj):
        return obj.user.is_active if obj.user else None

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if not can_see_salary(self.context["request"].user, obj):
            for f in SALARY_FIELDS:
                data.pop(f, None)
        data["full_name"] = f"{obj.first_name} {obj.last_name}".strip()
        return data

    def validate_salary(self, v):
        if v < 0:
            raise serializers.ValidationError("Salary cannot be negative.")
        return v

    def validate_hours_per_day(self, v):
        if not 0 < v <= 24:
            raise serializers.ValidationError("Hours per day must be between 0 and 24.")
        return v

    def validate_working_days(self, v):
        if not isinstance(v, list) or not v or any(not isinstance(d, int) or not 0 <= d <= 6 for d in v):
            raise serializers.ValidationError("Pick at least one working day (0 = Monday ... 6 = Sunday).")
        return sorted(set(v))

    def validate_username(self, v):
        v = v.strip()
        if not v:
            raise serializers.ValidationError("Enter a username.")
        return v

    def validate(self, attrs):
        full = (attrs.pop("full_name", "") or "").strip()
        if full and not (attrs.get("first_name") or attrs.get("last_name")):
            first, _, last = full.partition(" ")
            attrs["first_name"], attrs["last_name"] = first, last.strip()
        get = lambda k: attrs.get(k, getattr(self.instance, k, None))
        if not (get("first_name") or "").strip():
            raise serializers.ValidationError({"full_name": ["Enter the employee's full name."]})
        dept, branch = get("department"), get("branch")
        if dept and branch and dept.organization_id != branch.organization_id:
            raise serializers.ValidationError({"department": ["Department belongs to a different organization."]})
        start, end, hours = get("work_start"), get("work_end"), get("hours_per_day")
        if start and end:
            if end <= start:
                raise serializers.ValidationError({"work_end": ["The working day must end after it starts."]})
            span = (datetime.datetime.combine(datetime.date.today(), end)
                    - datetime.datetime.combine(datetime.date.today(), start)).total_seconds() / 3600
            if hours and float(hours) > span:
                raise serializers.ValidationError({"hours_per_day": [f"More hours than the working day allows ({span:g}h)."]})
        if self.instance is None:
            missing = {} if attrs.get("user") else {
                f: ["Required to create the employee's login."] for f in ("username", "password") if not attrs.get(f)}
            if not attrs.get("work_department"):
                missing["work_department"] = ["Pick the employee's department."]
            if missing:
                raise serializers.ValidationError(missing)
        if self.instance is not None and ("username" in attrs or "password" in attrs):
            raise serializers.ValidationError({"password": ["Use 'Reset password' to change a login."]})
        return attrs

    def create(self, validated):
        username, password = validated.pop("username", None), validated.pop("password", None)
        user = self.context["request"].user
        if validated.get("user"):
            if not validated.get("employee_number"):
                validated["employee_number"] = "EMP-" + uuid.uuid4().hex[:6].upper()
            return super().create(validated)
        return services.create_employee_with_login(validated, username, password, user)

    def update(self, instance, validated):
        if not can_see_salary(self.context["request"].user, instance):
            for f in SALARY_FIELDS:
                validated.pop(f, None)
        return super().update(instance, validated)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(style={"input_type": "password"})


class AccountStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()


class AttendanceSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    employee_number = serializers.CharField(source="employee.employee_number", read_only=True)
    branch_name = serializers.CharField(source="employee.branch.name", read_only=True)

    class Meta:
        model = Attendance
        fields = ["id", "employee", "employee_number", "employee_name", "branch_name", "date", "check_in", "check_out",
                  "worked_hours", "is_late", "left_early", "on_leave", "created_at"]
        read_only_fields = fields

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"


class TimeOffSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    decided_by_name = serializers.CharField(source="decided_by.username", read_only=True, default=None)
    type_label = serializers.CharField(source="get_type_display", read_only=True)

    class Meta:
        model = TimeOffRequest
        fields = ["id", "employee", "employee_name", "type", "type_label", "start_date", "end_date", "days", "reason",
                  "status", "decided_by", "decided_by_name", "decided_at", "decision_reason", "created_at"]
        read_only_fields = ["id", "employee", "days", "status", "decided_by", "decided_at", "decision_reason", "created_at"]
        extra_kwargs = {"reason": {"error_messages": {"blank": "Give a reason for the request."}}}

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": ["The end date cannot be before the start date."]})
        return attrs


class DecisionSerializer(serializers.Serializer):
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class ExpenseSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    project_code = serializers.CharField(source="project.project_code", read_only=True, default=None)
    project_name = serializers.CharField(source="project.name", read_only=True, default=None)
    category_label = serializers.CharField(source="get_category_display", read_only=True)
    has_receipt = serializers.SerializerMethodField()
    can_decide = serializers.SerializerMethodField()

    class Meta:
        model = Expense
        fields = ["id", "employee", "employee_name", "date", "category", "category_label", "amount", "currency",
                  "description", "receipt", "has_receipt", "project", "project_code", "project_name", "status",
                  "submitted_at", "decided_by", "decided_at", "reject_reason", "reimbursed_by", "reimbursed_at",
                  "reimbursement_reference", "can_decide", "created_at"]
        read_only_fields = ["id", "employee", "status", "submitted_at", "decided_by", "decided_at", "reject_reason",
                            "reimbursed_by", "reimbursed_at", "reimbursement_reference", "created_at"]
        extra_kwargs = {"receipt": {"write_only": True, "required": False}}

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"

    def get_has_receipt(self, obj):
        return bool(obj.receipt)

    def get_can_decide(self, obj):
        user = self.context["request"].user
        return obj.status == "submitted" and obj.employee.user_id != user.id and services.expense_approver_ok(obj, user)

    def validate_amount(self, v):
        if v <= 0:
            raise serializers.ValidationError("Amount must be greater than zero.")
        return v

    def validate_date(self, v):
        if v > datetime.date.today():
            raise serializers.ValidationError("The expense date cannot be in the future.")
        return v

    def validate_currency(self, v):
        v = v.strip().upper()
        if len(v) != 3 or not v.isalpha():
            raise serializers.ValidationError("Use a three-letter currency code, for example USD.")
        return v

    def validate(self, attrs):
        if self.instance and self.instance.status not in ("draft", "rejected"):
            raise serializers.ValidationError({"status": ["Only draft or rejected expenses can be changed."]})
        emp = self.instance.employee if self.instance else self.context.get("employee")
        if emp is not None and "project" in attrs:
            services.check_expense_project(emp, attrs["project"])
        return attrs


class ReimburseSerializer(serializers.Serializer):
    reference = serializers.CharField(required=False, allow_blank=True, default="")


class PayslipSerializer(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()
    employee_number = serializers.CharField(source="employee.employee_number", read_only=True)
    branch_name = serializers.CharField(source="employee.branch.name", read_only=True)
    period = serializers.DateField(input_formats=["%Y-%m", "%Y-%m-%d"])

    class Meta:
        model = Payslip
        fields = ["id", "employee", "employee_number", "employee_name", "branch_name", "period", "currency",
                  "base_salary", "allowances", "deductions", "working_days", "unpaid_leave_days",
                  "unpaid_leave_deduction", "net_pay", "status", "notes", "confirmed_by", "confirmed_at", "paid_by",
                  "paid_at", "payment_reference", "created_at"]
        read_only_fields = ["id", "currency", "base_salary", "working_days", "unpaid_leave_days",
                            "unpaid_leave_deduction", "net_pay", "status", "confirmed_by", "confirmed_at",
                            "paid_by", "paid_at", "payment_reference", "created_at"]
        validators = []

    def get_employee_name(self, obj):
        return f"{obj.employee.first_name} {obj.employee.last_name}"

    def validate_allowances(self, v):
        if v < 0:
            raise serializers.ValidationError("Allowances cannot be negative.")
        return v

    def validate_deductions(self, v):
        if v < 0:
            raise serializers.ValidationError("Deductions cannot be negative.")
        return v

    def validate_employee(self, emp):
        user = self.context["request"].user
        if not services.in_branch(user, emp.branch_id):
            raise serializers.ValidationError("You do not manage this employee's branch.")
        return emp


class GeneratePayslipsSerializer(serializers.Serializer):
    period = serializers.DateField(input_formats=["%Y-%m", "%Y-%m-%d"])
    branch = serializers.UUIDField(required=False)


class PayPayslipSerializer(serializers.Serializer):
    reference = serializers.CharField(required=False, allow_blank=True, default="")
