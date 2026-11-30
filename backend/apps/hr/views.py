import datetime
import mimetypes
import django_filters
from django.db.models import Q
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated, SAFE_METHODS
from apps.core.filters import CurrentUserFilter
from apps.core.mixins import BranchScopedMixin
from apps.core.responses import ok
from .models import Attendance, Department, Employee, Expense, Payslip, TimeOffRequest
from .serializers import (AccountStatusSerializer, AttendanceSerializer, DecisionSerializer, DepartmentSerializer,
                          EmployeeSerializer, ExpenseSerializer, GeneratePayslipsSerializer, PasswordResetSerializer,
                          PayPayslipSerializer, PayslipSerializer, ReimburseSerializer, TimeOffSerializer)
from . import services

DIRECTORY_ROLES = {"super_admin", "hr", "sales_manager", "finance", "project_manager"}


def is_hr(u):
    return u.is_super_admin or "hr" in u.role_codes


class DirectoryPermission(BasePermission):
    """Any role can read; only HR and Super Admin can write."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated or not u.role_codes:
            return False
        if request.method in SAFE_METHODS:
            return True
        return is_hr(u)


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.all().order_by("name")
    serializer_class = DepartmentSerializer
    permission_classes = [DirectoryPermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["name", "code"]


class EmployeePermission(DirectoryPermission):
    def has_permission(self, request, view):
        if view.action == "me":
            return request.user.is_authenticated
        return super().has_permission(request, view)


class EmployeeFilter(django_filters.FilterSet):
    present_on = django_filters.DateFilter(method="filter_present_on", label="Checked in on this date")

    class Meta:
        model = Employee
        fields = {"status": ["exact", "in"], "department": ["exact"], "work_department": ["exact"],
                  "branch": ["exact"], "position": ["exact"]}

    def filter_present_on(self, qs, name, value):
        return qs.filter(attendance__date=value).distinct()


class EmployeeViewSet(BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Employee.objects.select_related("department", "branch", "user").order_by("employee_number")
    serializer_class = EmployeeSerializer
    permission_classes = [EmployeePermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    search_fields = ["employee_number", "first_name", "last_name", "email", "position"]
    filterset_class = EmployeeFilter

    def get_queryset(self):
        qs = super().get_queryset()          # branch isolation first
        u = self.request.user
        if not (u.role_codes & DIRECTORY_ROLES):   # plain Employee role: own record only
            return qs.filter(user=u)
        return qs

    @action(detail=False, methods=["get"])
    def me(self, request):
        """My profile: my employee record, leave balance and approved time off."""
        emp = services.employee_of(request.user)
        approved = emp.time_off.filter(status="approved").order_by("-start_date")[:20]
        return ok({"employee": EmployeeSerializer(emp, context={"request": request}).data,
                   "balance": services.balance(emp),
                   "approved_time_off": TimeOffSerializer(approved, many=True).data})

    @action(detail=True, methods=["post"], url_path="reset-password")
    def reset_password(self, request, pk=None):
        s = PasswordResetSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        services.reset_password(self.get_object(), s.validated_data["password"], request.user)
        return ok(message="Password reset. Give the new password to the employee; it is not shown again.")

    @action(detail=True, methods=["post"])
    def account(self, request, pk=None):
        s = AccountStatusSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        emp = self.get_object()
        services.set_account_active(emp, s.validated_data["is_active"], request.user)
        emp.refresh_from_db()
        return ok(EmployeeSerializer(emp, context={"request": request}).data,
                  "Login activated" if s.validated_data["is_active"] else "Login deactivated")


# ---------------------------------------------------------------- shared scoping

class EmployeeRecordsMixin:
    """HR (and Super Admin) see the records of their branches. Everyone else sees their own."""
    branch_field = "employee__branch_id"
    broad_roles = {"hr"}

    def get_queryset(self):
        qs = super().get_queryset()                        # BranchScopedMixin: branch isolation first
        u = self.request.user
        if u.is_super_admin or u.role_codes & self.broad_roles:
            return qs
        return qs.filter(self.own_filter(u))

    def own_filter(self, u):
        return Q(employee__user=u)


class AttendanceFilter(django_filters.FilterSet):
    date_from = django_filters.DateFilter(field_name="date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="date", lookup_expr="lte")
    branch = django_filters.UUIDFilter(field_name="employee__branch_id")

    class Meta:
        model = Attendance
        fields = ["employee", "is_late", "left_early"]


class AttendanceViewSet(EmployeeRecordsMixin, BranchScopedMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Attendance.objects.select_related("employee__branch")
    serializer_class = AttendanceSerializer
    permission_classes = [IsAuthenticated]
    filterset_class = AttendanceFilter
    search_fields = ["employee__first_name", "employee__last_name", "employee__employee_number"]

    @action(detail=False, methods=["get"])
    def today(self, request):
        """My attendance: the open record (if any) and today's records."""
        emp = services.employee_of(request.user)
        rows = Attendance.objects.filter(employee=emp, date=timezone.localdate())
        open_row = rows.filter(check_out__isnull=True).first()
        return ok({"open": AttendanceSerializer(open_row).data if open_row else None,
                   "records": AttendanceSerializer(rows, many=True).data,
                   "on_leave": services.approved_leave_on(emp, timezone.localdate()),
                   "schedule": {"start": emp.work_start, "end": emp.work_end, "hours_per_day": emp.hours_per_day,
                                "working_days": emp.working_days}})

    @action(detail=False, methods=["post"], url_path="check-in")
    def check_in(self, request):
        return ok(AttendanceSerializer(services.check_in(request.user)).data, "Checked in", status=201)

    @action(detail=False, methods=["post"], url_path="check-out")
    def check_out(self, request):
        return ok(AttendanceSerializer(services.check_out(request.user)).data, "Checked out")

    @action(detail=False, methods=["get"])
    def summary(self, request):
        """Monthly summary per employee (HR). ?month=YYYY-MM, optional ?branch= and ?employee=."""
        if not is_hr(request.user):
            raise PermissionDenied("Only HR sees the attendance summary.")
        raw = request.query_params.get("month") or timezone.localdate().strftime("%Y-%m")
        try:
            month = datetime.datetime.strptime(raw, "%Y-%m").date()
        except ValueError:
            raise ValidationError({"month": ["Use the format YYYY-MM."]})
        emps = Employee.objects.select_related("branch").exclude(status="terminated").order_by("employee_number")
        if not request.user.is_super_admin:
            emps = emps.filter(branch_id__in=request.user.branch_ids())
        for key, field in (("branch", "branch_id"), ("employee", "id")):
            if request.query_params.get(key):
                emps = emps.filter(**{field: request.query_params[key]})
        return ok({"month": month.strftime("%Y-%m"), "rows": services.monthly_summary(emps, month.year, month.month)})


class TimeOffFilter(django_filters.FilterSet):
    branch = django_filters.UUIDFilter(field_name="employee__branch_id")
    active_on = django_filters.DateFilter(method="filter_active_on", label="Covers this date")

    class Meta:
        model = TimeOffRequest
        fields = ["employee", "status", "type"]

    def filter_active_on(self, qs, name, value):
        return qs.filter(start_date__lte=value, end_date__gte=value)


class TimeOffViewSet(EmployeeRecordsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    queryset = TimeOffRequest.objects.select_related("employee__branch", "decided_by")
    serializer_class = TimeOffSerializer
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]
    filterset_class = TimeOffFilter
    search_fields = ["employee__first_name", "employee__last_name", "reason"]

    def own_filter(self, u):       # a branch manager also sees (and decides on) the requests of their branch
        return Q(employee__user=u) | Q(employee__branch__manager=u)

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        req = services.request_time_off(request.user, **s.validated_data)
        return ok(TimeOffSerializer(req).data, "Time off requested", status=201)

    def _decide(self, request, approve):
        s = DecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        req = services.decide_time_off(self.get_object(), request.user, approve, s.validated_data["reason"])
        return ok(TimeOffSerializer(req).data, "Approved" if approve else "Rejected")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        return self._decide(request, True)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        return self._decide(request, False)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return ok(TimeOffSerializer(services.cancel_time_off(self.get_object(), request.user)).data, "Cancelled")

    @action(detail=False, methods=["get"])
    def balance(self, request):
        """Leave balance per type: mine, or ?employee= for HR."""
        emp_id = request.query_params.get("employee")
        if emp_id:
            if not is_hr(request.user):
                raise PermissionDenied("Only HR sees other employees' balances.")
            qs = Employee.objects.all() if request.user.is_super_admin else \
                Employee.objects.filter(branch_id__in=request.user.branch_ids())
            emp = qs.filter(pk=emp_id).first()
            if emp is None:
                raise Http404
        else:
            emp = services.employee_of(request.user)
        return ok(services.balance(emp))


class ExpenseFilter(django_filters.FilterSet):
    branch = django_filters.UUIDFilter(field_name="employee__branch_id")
    mine = CurrentUserFilter(field_name="employee__user", label="Only my own expenses")

    class Meta:
        model = Expense
        fields = {"employee": ["exact"], "status": ["exact"], "category": ["exact"], "project": ["exact", "isnull"]}


class ExpenseViewSet(EmployeeRecordsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Expense.objects.select_related("employee__branch", "project")
    serializer_class = ExpenseSerializer
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser, MultiPartParser, FormParser]
    http_method_names = ["get", "post", "put", "head", "options"]
    filterset_class = ExpenseFilter
    search_fields = ["description", "employee__first_name", "employee__last_name"]
    broad_roles = {"hr", "finance"}

    def own_filter(self, u):       # a PM sees the expenses booked on the projects they manage
        return Q(employee__user=u) | Q(project__manager=u)

    def get_serializer_context(self):
        ctx = super().get_serializer_context()
        if self.action == "create":
            ctx["employee"] = services.employee_of(self.request.user)
        return ctx

    def perform_create(self, serializer):
        serializer.save(employee=services.employee_of(self.request.user))

    def perform_update(self, serializer):
        if serializer.instance.employee.user_id != self.request.user.id:
            raise PermissionDenied("You can only change your own expenses.")
        serializer.save()

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return ok(self.get_serializer(services.submit_expense(self.get_object(), request.user)).data, "Submitted")

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        exp = services.decide_expense(self.get_object(), request.user, True)
        return ok(self.get_serializer(exp).data, "Expense approved")

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        s = DecisionSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        exp = services.decide_expense(self.get_object(), request.user, False, s.validated_data["reason"])
        return ok(self.get_serializer(exp).data, "Expense rejected")

    @action(detail=True, methods=["post"])
    def reimburse(self, request, pk=None):
        s = ReimburseSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        exp = services.reimburse_expense(self.get_object(), request.user, s.validated_data["reference"])
        return ok(self.get_serializer(exp).data, "Marked as reimbursed")

    @action(detail=True, methods=["get"])
    def receipt(self, request, pk=None):
        """The receipt file, for people who may see the expense. Receipts are never public under /media/."""
        exp = self.get_object()
        if not exp.receipt:
            raise Http404
        name = exp.receipt.name.rsplit("/", 1)[-1]
        response = FileResponse(exp.receipt.open("rb"), as_attachment=True, filename=name,
                                content_type=mimetypes.guess_type(name)[0] or "application/octet-stream")
        response["X-Content-Type-Options"] = "nosniff"
        return response


class PayslipPermission(BasePermission):
    """Read: own payslips for everyone, the branch for HR and Finance. Write: HR. Pay: Finance."""
    def has_permission(self, request, view):
        u = request.user
        if not u.is_authenticated:
            return False
        if request.method in SAFE_METHODS:
            return True
        if view.action == "pay":
            return u.is_super_admin or "finance" in u.role_codes
        return is_hr(u)


class PayslipFilter(django_filters.FilterSet):
    period = django_filters.DateFilter(field_name="period", input_formats=["%Y-%m", "%Y-%m-%d"])
    branch = django_filters.UUIDFilter(field_name="employee__branch_id")

    class Meta:
        model = Payslip
        fields = ["employee", "status"]


class PayslipViewSet(EmployeeRecordsMixin, BranchScopedMixin, viewsets.ModelViewSet):
    queryset = Payslip.objects.select_related("employee__branch")
    serializer_class = PayslipSerializer
    permission_classes = [PayslipPermission]
    http_method_names = ["get", "post", "put", "head", "options"]
    filterset_class = PayslipFilter
    search_fields = ["employee__first_name", "employee__last_name", "employee__employee_number"]
    broad_roles = {"hr", "finance"}

    def own_filter(self, u):       # employees see their payslips once HR has confirmed them
        return Q(employee__user=u, status__in=("confirmed", "paid"))

    def create(self, request, *args, **kwargs):
        s = self.get_serializer(data=request.data)
        s.is_valid(raise_exception=True)
        d = s.validated_data
        slip = services.generate_payslip(d["employee"], d["period"], request.user, d.get("allowances", 0),
                                         d.get("deductions", 0), d.get("notes", ""))
        return ok(self.get_serializer(slip).data, "Payslip created", status=201)

    def update(self, request, *args, **kwargs):
        slip = self.get_object()
        s = self.get_serializer(slip, data=request.data, partial=True)
        s.is_valid(raise_exception=True)
        d = {k: v for k, v in s.validated_data.items() if k in ("allowances", "deductions", "notes")}
        return ok(self.get_serializer(services.update_payslip(slip, request.user, **d)).data, "Payslip updated")

    @action(detail=False, methods=["post"])
    def generate(self, request):
        """Draft payslips for every active employee of the HR user's branches (or ?branch) for one month."""
        s = GeneratePayslipsSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        emps = Employee.objects.filter(status__in=("active", "on_leave"))
        if not request.user.is_super_admin:
            emps = emps.filter(branch_id__in=request.user.branch_ids())
        if s.validated_data.get("branch"):
            emps = emps.filter(branch_id=s.validated_data["branch"])
        created, skipped = services.generate_for_month(emps, s.validated_data["period"], request.user)
        return ok({"created": len(created), "skipped": len(skipped)},
                  f"{len(created)} payslip(s) created, {len(skipped)} skipped", status=201)

    @action(detail=True, methods=["post"])
    def confirm(self, request, pk=None):
        return ok(self.get_serializer(services.confirm_payslip(self.get_object(), request.user)).data, "Payslip confirmed")

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        s = PayPayslipSerializer(data=request.data)
        s.is_valid(raise_exception=True)
        slip = services.pay_payslip(self.get_object(), request.user, s.validated_data["reference"])
        return ok(self.get_serializer(slip).data, "Payslip paid (simulated)")
