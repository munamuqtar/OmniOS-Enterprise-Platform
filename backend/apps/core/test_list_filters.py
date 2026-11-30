"""The list filters and totals that the dashboard drill-down links rely on. Checked against the demo data:
each filter must return exactly the rows an independent query finds, must narrow the list, and must never
show another branch's rows."""
from decimal import Decimal
from io import StringIO
from django.core.management import call_command
from django.db.models import Sum
from django.test import TestCase, override_settings
from django.utils import timezone
from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.testing import api_client
from apps.crm.access import quotes_to_confirm
from apps.crm.models import Activity, Opportunity
from apps.finance.models import FinanceOrder, Invoice, Payment
from apps.hr.models import Attendance, Employee, Expense, TimeOffRequest
from apps.projects.models import Project, Task
from apps.sales.models import Quote, SalesOrder
from apps.timesheets.models import Timesheet

API = "/api/v1"


def listing(client, endpoint, **params):
    res = client.get(f"{API}{endpoint}", params)
    assert res.status_code == 200, (endpoint, params, res.status_code, res.data)
    return res.data


def money(qs, field, currency="currency"):
    rows = qs.order_by().values(currency).annotate(t=Sum(field)).order_by(currency)
    return [(r[currency], r["t"]) for r in rows]


@override_settings(DEBUG=True)
class ListFilterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())
        cls.mog = Branch.objects.get(name="Mogadishu")
        cls.hga = Branch.objects.get(name="Hargeisa")
        cls.today = timezone.localdate()

    def as_user(self, name):
        self.user = User.objects.get(username=name)
        return api_client(self.user)

    def same(self, client, endpoint, expected, narrows=True, **params):
        """The filtered list has exactly the expected rows; with narrows, fewer than the unfiltered list."""
        data = listing(client, endpoint, **params)
        self.assertEqual(data["count"], expected.count(), params)
        if expected.count() <= 20:
            self.assertEqual({str(r["id"]) for r in data["results"]}, {str(i) for i in expected.values_list("id", flat=True)})
        if narrows:
            self.assertLess(data["count"], listing(client, endpoint)["count"], f"{params} does not narrow {endpoint}")
        return data

    # ---- HR
    def test_employee_status_in_and_present_on(self):
        c = self.as_user("admin")
        self.same(c, "/employees/", Employee.objects.filter(status__in=["active", "on_leave"]), narrows=False,
                  status__in="active,on_leave")
        self.same(c, "/employees/", Employee.objects.filter(status="active", branch=self.mog), branch=self.mog.id,
                  status="active")
        day = Attendance.objects.order_by("-date").values_list("date", flat=True).first()
        present = Employee.objects.filter(attendance__date=day).distinct()
        self.assertGreater(present.count(), 0)
        self.same(c, "/employees/", present, present_on=day.isoformat())
        hr = self.as_user("hr")                                    # HR of Mogadishu: their branch only
        self.same(hr, "/employees/", present.filter(branch__in=self.user.branch_ids()), present_on=day.isoformat())

    def test_time_off_branch_and_active_on(self):
        c = self.as_user("admin")
        req = TimeOffRequest.objects.filter(status="approved").first()
        covering = TimeOffRequest.objects.filter(start_date__lte=req.start_date, end_date__gte=req.start_date)
        self.same(c, "/time-off/", covering, active_on=req.start_date.isoformat())
        self.same(c, "/time-off/", TimeOffRequest.objects.filter(employee__branch=self.hga), branch=self.hga.id)
        hr = self.as_user("hr")
        self.assertEqual(listing(hr, "/time-off/", branch=self.hga.id)["count"], 0)   # no other branch's rows

    def test_expense_branch_project_isnull_and_mine(self):
        c = self.as_user("admin")
        self.same(c, "/expenses/", Expense.objects.filter(project__isnull=True), project__isnull="true")
        self.same(c, "/expenses/", Expense.objects.filter(employee__branch=self.hga), branch=self.hga.id)
        hr = self.as_user("hr")                                    # HR sees the branch; mine keeps their own
        self.same(hr, "/expenses/", Expense.objects.filter(employee__user=self.user), narrows=False, mine="true")
        self.assertEqual(listing(hr, "/expenses/", mine="true")["count"],
                         Expense.objects.filter(employee__user=self.user).count())

    # ---- CRM and Sales
    def test_opportunity_stage_in_and_totals(self):
        c = self.as_user("admin")
        open_ = Opportunity.objects.filter(stage__in=["new", "qualified", "proposition"])
        data = self.same(c, "/opportunities/", open_, stage__in="new,qualified,proposition")
        self.assertEqual(Decimal(str(data["totals"]["expected_revenue"])), open_.aggregate(t=Sum("expected_revenue"))["t"])

    def test_activity_branch_due_on_and_due_before(self):
        c = self.as_user("admin")
        now = timezone.now()
        self.same(c, "/activities/", Activity.objects.filter(due_at__lt=now), due_before=now.isoformat())
        day = timezone.localtime(Activity.objects.exclude(due_at=None).values_list("due_at", flat=True).first()).date()
        self.same(c, "/activities/", Activity.objects.filter(due_at__date=day), due_on=day.isoformat())
        self.same(c, "/activities/", Activity.objects.filter(opportunity__branch=self.hga), branch=self.hga.id)
        s = self.as_user("sales")
        self.same(s, "/activities/", Activity.objects.filter(assigned_to=self.user, status="planned"), narrows=False,
                  mine="true", status="planned")

    def test_quotes_to_confirm(self):
        for name in ("sales_manager", "admin"):
            c = self.as_user(name)
            visible = Quote.objects.all() if self.user.is_super_admin else Quote.objects.filter(branch__in=self.user.branch_ids())
            expected = quotes_to_confirm(self.user, visible)
            self.assertGreater(expected.count(), 0)
            self.same(c, "/quotes/", expected, to_confirm="true")

    def test_sales_order_totals(self):
        c = self.as_user("admin")
        data = listing(c, "/sales-orders/", branch=self.mog.id)
        self.assertEqual([(r["currency"], Decimal(str(r["amount"]))) for r in data["totals"]["total"]],
                         money(SalesOrder.objects.filter(branch=self.mog), "total"))

    # ---- Projects
    def test_project_status_in_and_managed_by_me(self):
        c = self.as_user("admin")
        self.same(c, "/projects/", Project.objects.filter(status__in=["active", "completed"]),
                  status__in="active,completed")
        pm = self.as_user("pm")
        self.same(pm, "/projects/", Project.objects.filter(manager=self.user, branch__in=self.user.branch_ids()),
                  narrows=False, managed_by_me="true")

    def test_task_filters(self):
        c = self.as_user("admin")
        open_ = Task.objects.exclude(status="completed")
        self.same(c, "/tasks/", open_, status__in="todo,in_progress,review")
        self.same(c, "/tasks/", open_.filter(due_date__lt=self.today), status__in="todo,in_progress,review",
                  due_before=self.today.isoformat())
        self.same(c, "/tasks/", Task.objects.filter(project__branch=self.hga), branch=self.hga.id)
        pm = self.as_user("pm")
        self.same(pm, "/tasks/", Task.objects.filter(project__manager=self.user, project__branch__in=self.user.branch_ids()),
                  narrows=False, managed_by_me="true")
        emp = self.as_user("employee")
        self.same(emp, "/tasks/", Task.objects.filter(assigned_employee__user=self.user), narrows=False, mine="true")

    def test_timesheet_branch_managed_by_me_and_hours_total(self):
        c = self.as_user("admin")
        self.same(c, "/timesheets/", Timesheet.objects.filter(project__branch=self.hga), branch=self.hga.id)
        data = self.same(c, "/timesheets/", Timesheet.objects.filter(status="approved"), status="approved")
        self.assertEqual(Decimal(str(data["totals"]["hours"])),
                         Timesheet.objects.filter(status="approved").aggregate(t=Sum("hours"))["t"])
        pm = self.as_user("pm")
        mine = Timesheet.objects.filter(project__manager=self.user, status="approved")
        self.same(pm, "/timesheets/", mine, narrows=False, managed_by_me="true", status="approved")

    # ---- Finance
    def test_invoice_status_in_and_totals(self):
        c = self.as_user("admin")
        unpaid = Invoice.objects.filter(status__in=["issued", "partially_paid", "overdue"])
        data = self.same(c, "/invoices/", unpaid, narrows=False, status__in="issued,partially_paid,overdue")
        some = list(Invoice.objects.values_list("status", flat=True).distinct())[:1]
        self.same(c, "/invoices/", Invoice.objects.filter(status__in=some + ["cancelled"]),
                  narrows=Invoice.objects.exclude(status__in=some).exists(), status__in=",".join(some + ["cancelled"]))
        self.assertEqual([(r["currency"], Decimal(str(r["amount"]))) for r in data["totals"]["balance"]],
                         money(unpaid, "balance"))

    def test_payment_branch_status_in_and_totals(self):
        c = self.as_user("admin")
        counted = Payment.objects.filter(status__in=["confirmed", "reconciled"], invoice__branch=self.mog)
        data = self.same(c, "/payments/", counted, status__in="confirmed,reconciled", branch=self.mog.id)
        self.assertEqual([(r["currency"], Decimal(str(r["amount"]))) for r in data["totals"]["amount"]],
                         money(counted, "amount", "invoice__currency"))
        fin = self.as_user("finance")
        self.assertEqual(listing(fin, "/payments/", branch=self.hga.id)["count"], 0)    # no other branch's rows

    def test_finance_order_totals(self):
        c = self.as_user("finance")
        todo = FinanceOrder.objects.filter(status="to_invoice", branch__in=self.user.branch_ids())
        data = self.same(c, "/finance-orders/", todo, status="to_invoice")
        self.assertEqual([(r["currency"], Decimal(str(r["amount"]))) for r in data["totals"]["total"]], money(todo, "total"))

    # ---- Settings
    def test_branch_filter_on_branches(self):
        c = self.as_user("admin")
        self.same(c, "/branches/", Branch.objects.filter(id=self.hga.id), branch=self.hga.id)
        hr = self.as_user("hr")
        self.assertEqual(listing(hr, "/branches/", branch=self.hga.id)["count"], 0)

    def test_totals_count_every_row_not_only_the_page(self):
        c = self.as_user("admin")
        data = listing(c, "/timesheets/")
        self.assertEqual(len(data["results"]), min(20, data["count"]))
        self.assertEqual(Decimal(str(data["totals"]["hours"])), Timesheet.objects.aggregate(t=Sum("hours"))["t"])

    def test_dates_are_validated(self):
        c = self.as_user("admin")
        self.assertEqual(c.get(f"{API}/employees/", {"present_on": "yesterday"}).status_code, 400)
        self.assertEqual(c.get(f"{API}/tasks/", {"due_before": "2026-13-40"}).status_code, 400)
