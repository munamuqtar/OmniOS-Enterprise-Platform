import datetime
import zoneinfo
from decimal import Decimal
from unittest import mock
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.notifications.models import Notification
from apps.organizations.models import Organization
from apps.projects.models import Project, ProjectMember
from .models import Attendance, Employee, Expense, Payslip, TimeOffRequest

TZ = zoneinfo.ZoneInfo("Africa/Mogadishu")
MONDAY = datetime.date(2026, 11, 23)
PW = "Str0ng!Passw0rd"


def at(day, hour, minute=0):
    return datetime.datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)


def wrapped(res, code=200):
    assert res.status_code == code, (res.status_code, getattr(res, "data", None))
    return res.data["data"] if isinstance(res.data, dict) and "success" in res.data else res.data


class HRBase(TestCase):
    def setUp(self):
        self.org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=self.org, name="Mogadishu", branch_code="MOG")
        self.b = Branch.objects.create(organization=self.org, name="Nairobi", branch_code="NBO")
        self.hr_user = make_user("hr_a", "hr", [self.a])
        self.hr = api_client(self.hr_user)
        self.hr_b = api_client(make_user("hr_b", "hr", [self.b]))
        self.fin_user = make_user("fin_a", "finance", [self.a])
        self.fin = api_client(self.fin_user)
        self.pm_user = make_user("pm_a", "project_manager", [self.a])
        self.pm = api_client(self.pm_user)
        self.sales = api_client(make_user("sales_a", "sales_manager", [self.a]))
        self.admin = api_client(make_user("root", "super_admin", []))

    def new_employee(self, username="ali", email="ali@acme.test", salary="2200", **over):
        body = {"full_name": "Ali Hassan", "email": email, "phone": "+252 61 1", "branch": str(self.a.id),
                "hire_date": "2025-01-01", "position": "Developer", "salary": salary, "work_start": "08:00",
                "work_end": "16:00", "hours_per_day": "8", "working_days": [0, 1, 2, 3, 4],
                "work_department": "project", "username": username, "password": PW, **over}
        return self.hr.post("/api/v1/employees/", body, format="json")

    def employee(self, username="ali", email="ali@acme.test", **over):
        data = wrapped(self.new_employee(username, email, **over), 201)
        emp = Employee.objects.get(pk=data["id"])
        return emp, api_client(emp.user)


class EmployeeLoginTests(HRBase):
    def test_creating_an_employee_creates_the_login_in_the_same_transaction(self):
        res = self.new_employee()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertNotIn("password", res.data)
        emp = Employee.objects.get(email="ali@acme.test")
        self.assertEqual((emp.first_name, emp.last_name), ("Ali", "Hassan"))
        u = emp.user
        self.assertEqual((u.username, u.role_codes, u.branch_ids()), ("ali", {"employee"}, [self.a.id]))
        self.assertTrue(u.check_password(PW))
        login = api_client(u).get("/api/v1/auth/me/")
        self.assertEqual(login.status_code, 200)

    def test_duplicate_username_email_and_weak_password_are_field_errors(self):
        self.new_employee()
        res = self.new_employee(username="ALI", email="other@acme.test")
        self.assertEqual(res.status_code, 400)
        self.assertIn("username", res.data["errors"])
        res = self.new_employee(username="new1", email="ali@acme.test")
        self.assertIn("email", res.data["errors"])
        res = self.new_employee(username="new2", email="n2@acme.test", password="123")
        self.assertIn("password", res.data["errors"])
        res = self.hr.post("/api/v1/employees/", {"full_name": "No Login", "email": "x@acme.test",
                           "branch": str(self.a.id), "hire_date": "2025-01-01"}, format="json")
        self.assertEqual(set(res.data["errors"]), {"username", "password", "work_department"})
        self.assertEqual(User.objects.filter(username__in=["new1", "new2"]).count(), 0)

    def test_no_login_is_left_behind_when_the_employee_cannot_be_saved(self):
        Employee.objects.create(work_department="project", employee_number="E9", first_name="Old", last_name="One", email="dup@acme.test",
                                branch=self.a, hire_date=MONDAY)
        res = self.new_employee(username="ghost", email="dup@acme.test")
        self.assertEqual(res.status_code, 400)
        self.assertFalse(User.objects.filter(username="ghost").exists())

    def test_hr_only_manages_its_own_branches(self):
        res = self.hr_b.post("/api/v1/employees/", {"full_name": "X Y", "email": "xy@acme.test", "branch": str(self.a.id),
                             "hire_date": "2025-01-01", "username": "xy", "password": PW}, format="json")
        self.assertEqual(res.status_code, 400)
        emp, _ = self.employee()
        self.assertEqual(self.hr_b.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": PW + "x"},
                                        format="json").status_code, 404)

    def test_reset_password_and_deactivate(self):
        emp, _ = self.employee()
        weak = self.hr.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": "short"}, format="json")
        self.assertEqual(weak.status_code, 400)
        self.assertIn("password", weak.data["errors"])
        wrapped(self.hr.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": "N3w!Passw0rd"}, format="json"))
        emp.user.refresh_from_db()
        self.assertTrue(emp.user.check_password("N3w!Passw0rd"))
        data = wrapped(self.hr.post(f"/api/v1/employees/{emp.id}/account/", {"is_active": False}, format="json"))
        self.assertFalse(data["account_active"])
        self.assertEqual(self.sales.post(f"/api/v1/employees/{emp.id}/account/", {"is_active": True},
                                         format="json").status_code, 403)

    def test_hr_cannot_take_over_a_login_with_more_than_the_employee_role(self):
        emp = Employee.objects.create(work_department="project", employee_number="E7", first_name="Fa", last_name="Rah", email="f@acme.test",
                                      branch=self.a, hire_date=MONDAY, user=self.fin_user)
        res = self.hr.post(f"/api/v1/employees/{emp.id}/reset-password/", {"password": "N3w!Passw0rd"}, format="json")
        self.assertEqual(res.status_code, 403)

    def test_salary_is_visible_only_to_hr_finance_admin_and_self(self):
        emp, me = self.employee()
        for client, visible in ((self.hr, True), (self.fin, True), (self.admin, True), (me, True),
                                (self.sales, False), (self.pm, False)):
            with self.subTest(visible=visible):
                data = client.get(f"/api/v1/employees/{emp.id}/").data
                self.assertEqual("salary" in data, visible)

    def test_schedule_validation(self):
        res = self.new_employee(work_start="16:00", work_end="08:00")
        self.assertIn("work_end", res.data["errors"])
        res = self.new_employee(username="b", email="b@acme.test", working_days=[])
        self.assertIn("working_days", res.data["errors"])


@override_settings(TIME_ZONE="Africa/Mogadishu")
class AttendanceTests(HRBase):
    def clock(self, when):
        return mock.patch("apps.hr.services.timezone.localtime", return_value=when)

    def test_check_in_and_out_with_late_and_early_flags(self):
        emp, me = self.employee()
        with self.clock(at(MONDAY, 8, 20)):
            row = wrapped(me.post("/api/v1/attendance/check-in/"), 201)
        self.assertTrue(row["is_late"])
        with self.clock(at(MONDAY, 8, 30)):
            again = me.post("/api/v1/attendance/check-in/")
        self.assertEqual(again.status_code, 400)
        self.assertIn("check_in", again.data["errors"])
        with self.clock(at(MONDAY, 15, 50)):
            out = wrapped(me.post("/api/v1/attendance/check-out/"))
        self.assertEqual((Decimal(out["worked_hours"]), out["left_early"]), (Decimal("7.50"), True))
        self.assertEqual(me.post("/api/v1/attendance/check-out/").status_code, 400)

    def test_on_time_and_weekend_are_not_flagged(self):
        emp, me = self.employee()
        with self.clock(at(MONDAY, 8, 4)):
            self.assertFalse(wrapped(me.post("/api/v1/attendance/check-in/"), 201)["is_late"])
        with self.clock(at(MONDAY, 16, 30)):
            self.assertFalse(wrapped(me.post("/api/v1/attendance/check-out/"))["left_early"])
        saturday = MONDAY + datetime.timedelta(days=5)
        with self.clock(at(saturday, 11)):
            self.assertFalse(wrapped(me.post("/api/v1/attendance/check-in/"), 201)["is_late"])

    def test_approved_leave_suppresses_warnings(self):
        emp, me = self.employee()
        TimeOffRequest.objects.create(employee=emp, type="sick", start_date=MONDAY, end_date=MONDAY, days=1,
                                      reason="flu", status="approved")
        with self.clock(at(MONDAY, 11)):
            row = wrapped(me.post("/api/v1/attendance/check-in/"), 201)
        self.assertEqual((row["is_late"], row["on_leave"]), (False, True))

    def test_only_one_open_record_in_the_database(self):
        from django.db import IntegrityError, transaction
        emp, _ = self.employee()
        Attendance.objects.create(employee=emp, date=MONDAY, check_in=at(MONDAY, 8))
        with self.assertRaises(IntegrityError), transaction.atomic():
            Attendance.objects.create(employee=emp, date=MONDAY, check_in=at(MONDAY, 9))

    def test_hr_list_filters_and_monthly_summary(self):
        emp, me = self.employee()
        other, them = self.employee("bea", "bea@acme.test")
        for day, who in ((MONDAY, me), (MONDAY + datetime.timedelta(days=1), me), (MONDAY, them)):
            with self.clock(at(day, 8)):
                who.post("/api/v1/attendance/check-in/")
            with self.clock(at(day, 16)):
                who.post("/api/v1/attendance/check-out/")
        rows = self.hr.get(f"/api/v1/attendance/?employee={emp.id}&date_from={MONDAY}&date_to={MONDAY}").data["results"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(len(me.get("/api/v1/attendance/").data["results"]), 2)       # own records only
        self.assertEqual(self.hr_b.get("/api/v1/attendance/").data["count"], 0)       # other branch
        summary = wrapped(self.hr.get(f"/api/v1/attendance/summary/?month=2026-11&employee={emp.id}"))
        row = summary["rows"][0]
        self.assertEqual((row["days_present"], Decimal(row["worked_hours"]), row["working_days"]), (2, Decimal("16.00"), 21))
        self.assertEqual(me.get("/api/v1/attendance/summary/").status_code, 403)
        self.assertEqual(self.sales.get("/api/v1/attendance/summary/").status_code, 403)

    def test_user_without_employee_profile_gets_a_clear_error(self):
        res = self.sales.post("/api/v1/attendance/check-in/")
        self.assertEqual(res.status_code, 400)
        self.assertIn("employee", res.data["errors"])


class TimeOffTests(HRBase):
    def ask(self, client, start, end, type="annual", reason="Family visit"):
        return client.post("/api/v1/time-off/", {"type": type, "start_date": str(start), "end_date": str(end),
                                                  "reason": reason}, format="json")

    def test_days_are_working_days_and_dates_are_validated(self):
        emp, me = self.employee()
        req = wrapped(self.ask(me, MONDAY, MONDAY + datetime.timedelta(days=6)), 201)      # Mon..Sun
        self.assertEqual(Decimal(req["days"]), Decimal("5.0"))
        bad = self.ask(me, MONDAY, MONDAY - datetime.timedelta(days=1))
        self.assertIn("end_date", bad.data["errors"])
        weekend = self.ask(me, MONDAY + datetime.timedelta(days=5), MONDAY + datetime.timedelta(days=6))
        self.assertIn("start_date", weekend.data["errors"])
        self.assertIn("reason", self.ask(me, MONDAY, MONDAY, reason="").data["errors"])

    def test_no_overlap_with_an_existing_request(self):
        emp, me = self.employee()
        rid = wrapped(self.ask(me, MONDAY, MONDAY + datetime.timedelta(days=2)), 201)["id"]
        wrapped(self.hr.post(f"/api/v1/time-off/{rid}/approve/"))
        clash = self.ask(me, MONDAY + datetime.timedelta(days=2), MONDAY + datetime.timedelta(days=3), type="sick")
        self.assertEqual(clash.status_code, 400)
        self.assertIn("overlap", str(clash.data["errors"]["start_date"]))

    def test_approval_rules_and_balance(self):
        emp, me = self.employee()
        rid = wrapped(self.ask(me, MONDAY, MONDAY + datetime.timedelta(days=1)), 201)["id"]
        self.assertTrue(Notification.objects.filter(recipient=self.hr_user, kind="time_off_requested").exists())
        self.assertEqual(me.post(f"/api/v1/time-off/{rid}/approve/").status_code, 403)         # not their own
        self.assertEqual(self.hr_b.post(f"/api/v1/time-off/{rid}/approve/").status_code, 404)  # other branch
        self.assertEqual(self.hr.post(f"/api/v1/time-off/{rid}/reject/", {}, format="json").status_code, 400)
        wrapped(self.hr.post(f"/api/v1/time-off/{rid}/approve/"))
        bal = wrapped(me.get("/api/v1/time-off/balance/"))
        self.assertEqual((Decimal(bal["annual"]["used"]), Decimal(bal["annual"]["remaining"])), (Decimal("2"), Decimal("19")))
        self.assertIsNone(bal["unpaid"]["remaining"])
        self.assertTrue(Notification.objects.filter(recipient=emp.user, kind="time_off_decided").exists())
        profile = wrapped(me.get("/api/v1/employees/me/"))
        self.assertEqual(len(profile["approved_time_off"]), 1)

    def test_branch_manager_can_decide(self):
        manager = make_user("boss", "sales_manager", [self.a])
        self.a.manager = manager
        self.a.save()
        emp, me = self.employee()
        rid = wrapped(self.ask(me, MONDAY, MONDAY), 201)["id"]
        boss = api_client(manager)
        self.assertEqual(len(boss.get("/api/v1/time-off/?status=pending").data["results"]), 1)
        self.assertEqual(wrapped(boss.post(f"/api/v1/time-off/{rid}/reject/", {"reason": "Release week"},
                                           format="json"))["status"], "rejected")

    def test_entitlement_cannot_be_exceeded(self):
        emp, me = self.employee()
        res = self.ask(me, datetime.date(2026, 6, 1), datetime.date(2026, 7, 10))     # 30 working days
        self.assertEqual(res.status_code, 400)
        self.assertIn("type", res.data["errors"])


class ExpenseTests(HRBase):
    def setUp(self):
        super().setUp()
        self.emp, self.me = self.employee()
        client = Client.objects.create(name="Cli", email="c@x.com", branch=self.a)
        self.project = Project.objects.create(project_code="P1", name="ERP", client=client, branch=self.a,
                                              manager=self.pm_user, start_date=MONDAY, end_date=MONDAY, status="active")

    def create(self, client=None, **over):
        body = {"date": "2026-11-20", "category": "travel", "amount": "45.50", "currency": "usd",
                "description": "Taxi to the client", **over}
        return (client or self.me).post("/api/v1/expenses/", body, format="json")

    def test_project_expense_flow_pm_approves_finance_reimburses(self):
        self.assertIn("project", self.create(project=str(self.project.id)).data["errors"])      # not a member
        ProjectMember.objects.create(project=self.project, employee=self.emp)
        exp = wrapped(self.create(project=str(self.project.id)), 201)
        self.assertEqual((exp["status"], exp["currency"]), ("draft", "USD"))
        wrapped(self.me.post(f"/api/v1/expenses/{exp['id']}/submit/"))
        self.assertEqual(self.hr.post(f"/api/v1/expenses/{exp['id']}/approve/").status_code, 403)   # PM's project
        self.assertEqual(self.fin.post(f"/api/v1/expenses/{exp['id']}/reimburse/").status_code, 400)  # not approved
        on_project = self.pm.get(f"/api/v1/expenses/?project={self.project.id}").data["results"]
        self.assertEqual([e["id"] for e in on_project], [exp["id"]])
        self.assertTrue(on_project[0]["can_decide"])
        wrapped(self.pm.post(f"/api/v1/expenses/{exp['id']}/approve/"))
        done = wrapped(self.fin.post(f"/api/v1/expenses/{exp['id']}/reimburse/", {}, format="json"))
        self.assertEqual(done["status"], "reimbursed")
        self.assertTrue(done["reimbursement_reference"].startswith("SIM-EXP-"))
        self.assertTrue(Notification.objects.filter(recipient=self.emp.user, kind="expense_reimbursed").exists())

    def test_other_expense_hr_approves_and_rejection_needs_reason(self):
        exp = wrapped(self.create(), 201)
        wrapped(self.me.post(f"/api/v1/expenses/{exp['id']}/submit/"))
        self.assertEqual(self.pm.post(f"/api/v1/expenses/{exp['id']}/approve/").status_code, 404)    # not visible to PM
        self.assertEqual(self.hr.post(f"/api/v1/expenses/{exp['id']}/reject/", {}, format="json").status_code, 400)
        rej = wrapped(self.hr.post(f"/api/v1/expenses/{exp['id']}/reject/", {"reason": "No receipt"}, format="json"))
        self.assertEqual(rej["reject_reason"], "No receipt")
        wrapped(self.me.put(f"/api/v1/expenses/{exp['id']}/", {"date": "2026-11-20", "category": "travel",
                            "amount": "40", "currency": "USD", "description": "Taxi"}, format="json"))
        wrapped(self.me.post(f"/api/v1/expenses/{exp['id']}/submit/"))
        self.assertEqual(wrapped(self.hr.post(f"/api/v1/expenses/{exp['id']}/approve/"))["status"], "approved")

    def test_validation(self):
        res = self.create(amount="0", date="2099-01-01", currency="dollars")
        self.assertEqual(set(res.data["errors"]) >= {"amount", "date", "currency"}, True)

    def test_receipt_type_and_size_and_protected_download(self):
        bad = self.me.post("/api/v1/expenses/", {"date": "2026-11-20", "category": "meals", "amount": "12",
                           "description": "Lunch", "receipt": SimpleUploadedFile("r.exe", b"MZ", "application/octet-stream")},
                           format="multipart")
        self.assertIn("receipt", bad.data["errors"])
        big = SimpleUploadedFile("r.pdf", b"%PDF" + b"0" * (2 * 1024 * 1024 + 1), "application/pdf")
        res = self.me.post("/api/v1/expenses/", {"date": "2026-11-20", "category": "meals", "amount": "12",
                           "description": "Lunch", "receipt": big}, format="multipart")
        self.assertIn("receipt", res.data["errors"])
        with self.settings(MEDIA_ROOT=self._tmp()):
            ok = self.me.post("/api/v1/expenses/", {"date": "2026-11-20", "category": "meals", "amount": "12",
                              "description": "Lunch", "receipt": SimpleUploadedFile("r.pdf", b"%PDF-1.4", "application/pdf")},
                              format="multipart")
            self.assertEqual(ok.status_code, 201, ok.data)
            eid = ok.data["id"]
            self.assertNotIn("receipt", ok.data)                    # no public file URL is exposed
            self.assertEqual(self.me.get(f"/api/v1/expenses/{eid}/receipt/").status_code, 200)
            self.assertEqual(self.hr.get(f"/api/v1/expenses/{eid}/receipt/").status_code, 200)
            _, stranger = self.employee("zed", "zed@acme.test")
            self.assertEqual(stranger.get(f"/api/v1/expenses/{eid}/receipt/").status_code, 404)
            self.assertEqual(self.sales.get(f"/api/v1/expenses/{eid}/receipt/").status_code, 404)

    def _tmp(self):
        import tempfile, shutil
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        return d


class PayrollTests(HRBase):
    def test_payslip_with_unpaid_leave_and_the_full_flow(self):
        emp, me = self.employee(salary="2100")
        TimeOffRequest.objects.create(employee=emp, type="unpaid", start_date=MONDAY, end_date=MONDAY + datetime.timedelta(days=1),
                                      days=2, reason="personal", status="approved")
        slip = wrapped(self.hr.post("/api/v1/payslips/", {"employee": str(emp.id), "period": "2026-11",
                                    "allowances": "150", "deductions": "50"}, format="json"), 201)
        # November 2026 has 21 working days: 2100 / 21 = 100 a day, 2 unpaid days = 200
        self.assertEqual((slip["working_days"], Decimal(slip["unpaid_leave_days"]), Decimal(slip["unpaid_leave_deduction"]),
                          Decimal(slip["net_pay"])), (21, Decimal("2.0"), Decimal("200.00"), Decimal("2000.00")))
        dup = self.hr.post("/api/v1/payslips/", {"employee": str(emp.id), "period": "2026-11"}, format="json")
        self.assertIn("period", dup.data["errors"])
        self.assertEqual(me.get("/api/v1/payslips/").data["count"], 0)                   # draft: not shown yet
        self.assertEqual(self.fin.post(f"/api/v1/payslips/{slip['id']}/pay/").status_code, 400)   # not confirmed
        self.assertEqual(self.fin.post(f"/api/v1/payslips/{slip['id']}/confirm/").status_code, 403)
        wrapped(self.hr.post(f"/api/v1/payslips/{slip['id']}/confirm/"))
        self.assertEqual(self.hr.post(f"/api/v1/payslips/{slip['id']}/pay/").status_code, 403)
        paid = wrapped(self.fin.post(f"/api/v1/payslips/{slip['id']}/pay/", {}, format="json"))
        self.assertEqual(paid["status"], "paid")
        self.assertEqual([p["id"] for p in me.get("/api/v1/payslips/").data["results"]], [slip["id"]])
        self.assertTrue(Notification.objects.filter(recipient=emp.user, kind="payslip_paid").exists())
        self.assertTrue(AuditLog.objects.filter(record_type="payslip", action="status_change").count() >= 2)

    def test_generate_for_the_month_and_permissions(self):
        self.employee()
        self.employee("bea", "bea@acme.test")
        res = wrapped(self.hr.post("/api/v1/payslips/generate/", {"period": "2026-11"}, format="json"), 201)
        self.assertEqual(res, {"created": 2, "skipped": 0})
        self.assertEqual(wrapped(self.hr.post("/api/v1/payslips/generate/", {"period": "2026-11"}, format="json"), 201),
                         {"created": 0, "skipped": 2})
        self.assertEqual(Payslip.objects.count(), 2)
        self.assertEqual(self.sales.get("/api/v1/payslips/").data["count"], 0)
        self.assertEqual(self.sales.post("/api/v1/payslips/generate/", {"period": "2026-11"}, format="json").status_code, 403)
        self.assertEqual(self.hr_b.get("/api/v1/payslips/").data["count"], 0)
        self.assertEqual(self.fin.get("/api/v1/payslips/").data["count"], 2)


class EmployeeJourneyTests(HRBase):
    """Acceptance scenario 5, through the API."""

    def test_hr_creates_employee_who_works_requests_leave_claims_and_gets_paid(self):
        emp, me = self.employee("hawa", "hawa@acme.test", salary="1800")
        self.assertEqual(me.get("/api/v1/auth/me/").data["data"]["roles"], ["employee"])
        with mock.patch("apps.hr.services.timezone.localtime", return_value=at(MONDAY, 8)):
            wrapped(me.post("/api/v1/attendance/check-in/"), 201)
        with mock.patch("apps.hr.services.timezone.localtime", return_value=at(MONDAY, 16, 15)):
            wrapped(me.post("/api/v1/attendance/check-out/"))
        leave = wrapped(me.post("/api/v1/time-off/", {"type": "annual", "start_date": "2026-12-14",
                                "end_date": "2026-12-15", "reason": "Wedding"}, format="json"), 201)
        wrapped(self.hr.post(f"/api/v1/time-off/{leave['id']}/approve/"))
        exp = wrapped(me.post("/api/v1/expenses/", {"date": "2026-11-23", "category": "transport", "amount": "8",
                              "description": "Bus to site"}, format="json"), 201)
        wrapped(me.post(f"/api/v1/expenses/{exp['id']}/submit/"))
        wrapped(self.hr.post(f"/api/v1/expenses/{exp['id']}/approve/"))
        wrapped(self.fin.post(f"/api/v1/expenses/{exp['id']}/reimburse/", {}, format="json"))
        slip = wrapped(self.hr.post("/api/v1/payslips/", {"employee": str(emp.id), "period": "2026-11"}, format="json"), 201)
        wrapped(self.hr.post(f"/api/v1/payslips/{slip['id']}/confirm/"))
        wrapped(self.fin.post(f"/api/v1/payslips/{slip['id']}/pay/", {}, format="json"))
        mine = me.get("/api/v1/payslips/").data["results"]
        self.assertEqual((len(mine), mine[0]["status"], Decimal(mine[0]["net_pay"])), (1, "paid", Decimal("1800.00")))
        dash = wrapped(me.get("/api/v1/dashboard/me/"))
        self.assertEqual(Decimal(str(dash["kpis"]["annual_leave_remaining"])), Decimal("19"))
        self.assertIn("present_today", wrapped(self.hr.get("/api/v1/dashboard/hr/"))["kpis"])
        self.assertEqual(self.pm.get(f"/api/v1/payslips/{slip['id']}/").status_code, 404)
        self.assertEqual(self.sales.get("/api/v1/dashboard/me/").status_code, 403)          # no employee profile
