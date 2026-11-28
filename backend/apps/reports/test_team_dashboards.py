import datetime
from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client, Opportunity
from apps.hr.models import Employee
from apps.organizations.models import Organization
from apps.projects.models import Project, Task
from apps.sales.models import Quote

TODAY = datetime.date.today()


def kpis(res):
    return res.data["data"]


class TeamDashboardTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.ali, self.bea = make_user("ali", "sales", [self.a]), make_user("bea", "sales", [self.a])
        self.boss, self.boss2 = make_user("boss", "sales_manager", [self.a]), make_user("boss2", "sales_manager", [self.a])
        for owner, rev in ((self.ali, 100), (self.ali, 50), (self.bea, 300)):
            Opportunity.objects.create(name=f"o{rev}", contact_name="C", contact_email="c@x.com", contact_phone="+252 61",
                                       expected_revenue=rev, branch=self.a, owner=owner)
        cli = Client.objects.create(name="C", email="c@x.com", branch=self.a)
        for n, who in enumerate((self.ali, self.bea, self.boss2, self.boss)):
            Quote.objects.create(quote_number=f"Q{n}", client=cli, branch=self.a, valid_until=TODAY + datetime.timedelta(days=9),
                                 status="pending_approval", salesperson=who, created_by=who)

    def test_sales_manager_sees_team_pipeline_and_quotations_to_confirm(self):
        d = kpis(api_client(self.boss).get("/api/v1/dashboard/sales/"))
        self.assertEqual(d["kpis"]["quotations_to_confirm"], 2)              # ali's and bea's, not his own or boss2's
        team = {r["salesperson"]: (r["open_opportunities"], float(r["pipeline_value"])) for r in d["team_pipeline"]}
        self.assertEqual(team, {"ali": (2, 150.0), "bea": (1, 300.0)})
        admin = kpis(api_client(make_user("root", "super_admin", [])).get("/api/v1/dashboard/sales/"))
        self.assertEqual(admin["kpis"]["quotations_to_confirm"], 4)

    def test_sales_employee_sees_only_own_figures(self):
        d = kpis(api_client(self.ali).get("/api/v1/dashboard/sales/"))
        self.assertEqual((d["kpis"]["opportunities"], float(d["kpis"]["pipeline_value"]), d["kpis"]["quotations"]), (2, 150.0, 1))
        self.assertNotIn("team_pipeline", d)
        self.assertNotIn("quotations_to_confirm", d["kpis"])

    def test_project_manager_sees_tasks_by_employee_and_overdue(self):
        pm = make_user("pm", "project_manager", [self.a])
        dev, dev2 = make_user("dev", "project_employee", [self.a]), make_user("dev2", "project_employee", [self.a])
        p = Project.objects.create(project_code="P1", name="P", client=Client.objects.first(), branch=self.a, manager=pm,
                                   start_date=TODAY, end_date=TODAY, status="active")
        mk = lambda emp, due, status="todo": Task.objects.create(project=p, title="t", assigned_employee=emp.employee_profile,
                                                                 start_date=TODAY - datetime.timedelta(days=9), due_date=due,
                                                                 estimated_hours=5, status=status)
        mk(dev, TODAY - datetime.timedelta(days=1))
        mk(dev, TODAY + datetime.timedelta(days=4))
        mk(dev2, TODAY + datetime.timedelta(days=4))
        mk(dev2, TODAY - datetime.timedelta(days=3), status="completed")
        rows = kpis(api_client(pm).get("/api/v1/dashboard/projects/"))["tasks_by_employee"]
        self.assertEqual([(r["employee"], r["open_tasks"], r["overdue_tasks"]) for r in rows],
                         [("dev Test", 2, 1), ("dev2 Test", 1, 0)])

    def test_hr_headcount_by_department(self):
        hr = make_user("hr", "hr", [self.a])
        Employee.objects.create(employee_number="X1", first_name="F", last_name="F", email="f@x.com", branch=self.a,
                                hire_date=TODAY, work_department="finance")
        d = kpis(api_client(hr).get("/api/v1/dashboard/hr/"))["headcount_by_department"]
        self.assertEqual((d["sales"], d["finance"], d["project"]), (2, 1, 0))
