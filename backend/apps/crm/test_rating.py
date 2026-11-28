from django.test import TestCase
from apps.audit.models import AuditLog
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.organizations.models import Organization
from .models import Opportunity


class RatingTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("seller", "sales", [self.a])
        self.s = api_client(self.seller)
        mk = lambda name, stars, rev: Opportunity.objects.create(
            name=name, contact_name="C", contact_email=f"{name}@x.com", contact_phone="+252 61", expected_revenue=rev,
            branch=self.a, priority=stars, owner=self.seller)
        self.low, self.top, self.mid = mk("low", 1, 900), mk("top", 5, 100), mk("mid", 3, 500)

    def rate(self, value, client=None, opp=None):
        return (client or self.s).patch(f"/api/v1/opportunities/{(opp or self.low).id}/", {"priority": value}, format="json")

    def test_defaults_to_zero_and_patch_saves_with_an_audit_entry(self):
        new = self.s.post("/api/v1/opportunities/", {"name": "N", "contact_name": "C", "contact_email": "n@x.com",
                          "contact_phone": "+252 61 1", "expected_revenue": "10"}, format="json")
        self.assertEqual(new.data["priority"], 0)
        res = self.rate(4)
        self.assertEqual((res.status_code, res.data["priority"]), (200, 4))
        log = AuditLog.objects.filter(record_type="opportunity", record_id=str(self.low.id), action="update").latest("created_at")
        self.assertEqual((log.old_values, log.new_values), ({"priority": 1}, {"priority": 4}))
        self.assertEqual(self.rate(0).data["priority"], 0)
        self.low.refresh_from_db()
        self.assertEqual((self.low.name, self.low.stage), ("low", "new"))            # nothing else changed

    def test_only_0_to_5(self):
        for bad in (6, -1, "x", 2.5):
            with self.subTest(value=bad):
                res = self.rate(bad)
                self.assertEqual(res.status_code, 400)
                self.assertIn("priority", res.data["errors"])
        self.low.refresh_from_db()
        self.assertEqual(self.low.priority, 1)

    def test_permissions_and_branch_isolation(self):
        for role in ("hr", "finance", "project_manager", "employee"):
            with self.subTest(role=role):
                self.assertEqual(self.rate(3, api_client(make_user(f"u_{role}", role, [self.a]))).status_code, 403)
        self.assertEqual(self.rate(3, api_client(make_user("sales_b", "sales", [self.b]))).status_code, 404)

    def test_board_sorts_and_filters_by_stars(self):
        def names(**params):
            cards = self.s.get("/api/v1/opportunities/board/", params).data["data"]["columns"][0]["cards"]
            return [c["name"] for c in cards]
        self.assertEqual(names(sort="stars"), ["top", "mid", "low"])
        self.assertEqual(names(sort="revenue"), ["low", "mid", "top"])
        self.assertEqual(names(min_priority=3, sort="stars"), ["top", "mid"])
        self.assertEqual(names(priority=3), ["mid"])
        board = self.s.get("/api/v1/opportunities/board/", {"min_priority": 3}).data["data"]
        self.assertEqual(board["columns"][0]["count"], 2)                            # totals follow the filter
        self.assertEqual(self.s.get("/api/v1/opportunities/board/", {"min_priority": 9}).status_code, 400)
        self.assertEqual(self.s.get("/api/v1/opportunities/board/", {"sort": "nope"}).status_code, 400)
