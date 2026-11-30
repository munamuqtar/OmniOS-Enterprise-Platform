"""Every dashboard card that is a link leads to a list whose count (or total) equals the card, for the same user."""
from decimal import Decimal
from io import StringIO
from django.core.management import call_command
from django.test import TestCase, override_settings
from apps.accounts.models import User
from apps.branches.models import Branch
from apps.core.testing import api_client

API = "/api/v1"
# (user, dashboard). Each one is checked for all of the user's branches and for one seeded branch.
CASES = [
    ("admin", "executive"), ("admin", "hr"), ("admin", "sales"), ("admin", "projects"), ("admin", "finance"),
    ("hr", "hr"), ("hr_hargeisa", "hr"),
    ("sales_manager", "sales"), ("sales", "sales"), ("sm_nairobi", "sales"),
    ("pm", "projects"), ("pm_hargeisa", "projects"),
    ("finance", "finance"), ("finance_clerk", "finance"),
    ("employee", "me"), ("sales", "me"), ("dev_hargeisa", "me"),
]
NOT_LINKED = {"attendance_hours_this_week", "timesheet_hours_this_week", "annual_leave_remaining", "sick_leave_remaining"}


def body(res):
    assert res.status_code == 200, (res.status_code, getattr(res, "data", None))
    d = res.data                       # views that call ok() wrap themselves; lists are wrapped by the renderer
    return d["data"] if isinstance(d, dict) and "success" in d else d


def as_money(rows):
    return [(r["currency"], Decimal(str(r["amount"]))) for r in rows]


@override_settings(DEBUG=True)
class DrilldownConsistencyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=StringIO())

    def check_dashboard(self, username, dashboard, branch=None):
        client = api_client(User.objects.get(username=username))
        query = {"branch": str(branch.id)} if branch else {}
        data = body(client.get(f"{API}/dashboard/{dashboard}/", query))
        links = data["drilldown"]
        self.assertTrue(links, f"{dashboard} has no drill-down links")
        unlinked = set(data["kpis"]) - set(links)
        self.assertLessEqual(unlinked, NOT_LINKED, f"{dashboard}: cards without a link")
        for kpi, spec in links.items():
            with self.subTest(user=username, dashboard=dashboard, branch=branch and branch.name, kpi=kpi):
                if branch:
                    self.assertEqual(spec["params"].get("branch"), str(branch.id), "branch selector not carried over")
                listing = body(client.get(f"{API}{spec['endpoint']}", spec["params"]))
                card = data["kpis"][kpi]
                if spec["total"]:
                    total = listing["totals"][spec["total"]]
                    if isinstance(card, list):
                        self.assertEqual(as_money(total), as_money(card))
                    else:
                        self.assertEqual(Decimal(str(total)), Decimal(str(card)))
                else:
                    self.assertEqual(listing["count"], card)

    def test_every_card_matches_its_list(self):
        for username, dashboard in CASES:
            user = User.objects.get(username=username)
            seeded = Branch.objects.get(name="Mogadishu") if user.is_super_admin else \
                Branch.objects.get(id=next(iter(user.branch_ids())))
            self.check_dashboard(username, dashboard)
            if dashboard != "me":
                self.check_dashboard(username, dashboard, seeded)

    def test_a_project_manager_counts_only_the_projects_they_manage(self):
        """The PM's lists show the whole branch, so the links must narrow to their projects (managed_by_me)."""
        import datetime
        from apps.projects.models import Project, Task
        pm = User.objects.get(username="pm")
        ref = Project.objects.filter(manager=pm).first()
        other = Project.objects.create(project_code="ZZ-1", name="Someone else's", client=ref.client, branch=ref.branch,
                                       start_date=ref.start_date, end_date=ref.end_date, status="active")
        Task.objects.create(project=other, title="Late", due_date=datetime.date(2020, 1, 1))
        self.check_dashboard("pm", "projects")
        self.check_dashboard("pm", "projects", ref.branch)

    def test_the_seed_makes_the_check_meaningful(self):
        """Most cards must be non-zero for the admin, or equal counts would prove little."""
        data = body(api_client(User.objects.get(username="admin")).get(f"{API}/dashboard/executive/"))
        zero = [k for k, v in data["kpis"].items() if v in (0, [])]
        self.assertEqual(zero, [])

    def test_a_branch_the_user_cannot_see_is_refused(self):
        other = Branch.objects.get(name="Nairobi")
        res = api_client(User.objects.get(username="hr")).get(f"{API}/dashboard/hr/", {"branch": str(other.id)})
        self.assertEqual(res.status_code, 403)
