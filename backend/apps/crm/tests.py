from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import make_user, api_client
from apps.organizations.models import Organization
from .models import Lead, Client
from .models import Opportunity
from apps.crm.models import Client

QUAL = {"business_requirement": "ERP", "budget": "5000.00",
        "customer_interest": "high", "expected_timeline": "3 months"}

class LeadWorkflowTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.sales = make_user("sales_a", "sales", [self.a])
        self.c = api_client(self.sales)

    def _lead(self, email="l@x.com", branch=None):
        res = self.c.post("/api/v1/leads/", {"name": "Lee", "company_name": "LeeCo",
                          "email": email, "branch": str(branch or self.a.id)}, format="json")
        return res

    def test_create_lead_defaults(self):
        res = self._lead()
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.data["status"], "new")
        self.assertEqual(Lead.objects.get().owner, self.sales)

    def test_cannot_create_in_other_branch(self):
        self.assertEqual(self._lead(branch=self.b.id).status_code, 400)

    def test_branch_isolation_on_list(self):
        self._lead()
        Lead.objects.create(name="Other", email="o@x.com", branch=self.b)
        res = self.c.get("/api/v1/leads/")
        self.assertEqual(len(res.data["results"]), 1)

    def test_unqualify_requires_reason(self):
        lid = self._lead().data["id"]
        self.assertEqual(self.c.post(f"/api/v1/leads/{lid}/unqualify/", {}, format="json").status_code, 400)
        res = self.c.post(f"/api/v1/leads/{lid}/unqualify/", {"reason": "No budget"}, format="json")
        self.assertEqual(res.status_code, 200)

    def test_qualify_requires_all_fields(self):
        lid = self._lead().data["id"]
        res = self.c.post(f"/api/v1/leads/{lid}/qualify/", {"budget": "10"}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_cannot_convert_unqualified_lead(self):
        lid = self._lead().data["id"]
        res = self.c.post(f"/api/v1/leads/{lid}/convert/", {}, format="json")
        self.assertEqual(res.status_code, 400)

    def test_convert_happy_path_and_history(self):
        lid = self._lead().data["id"]
        self.c.post(f"/api/v1/leads/{lid}/qualify/", QUAL, format="json")
        res = self.c.post(f"/api/v1/leads/{lid}/convert/", {"address": "Mogadishu"}, format="json")
        self.assertEqual(res.status_code, 201)
        lead = Lead.objects.get(pk=lid)
        self.assertEqual(lead.status, "converted")
        self.assertEqual(lead.converted_client.email, "l@x.com")
        self.assertEqual(lead.history.count(), 2)   # qualified, converted

    def test_duplicate_client_blocks_conversion(self):
        Client.objects.create(name="Old", email="L@x.com", branch=self.a)
        lid = self._lead().data["id"]
        self.c.post(f"/api/v1/leads/{lid}/qualify/", QUAL, format="json")
        res = self.c.post(f"/api/v1/leads/{lid}/convert/", {}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(Lead.objects.get(pk=lid).status, "qualified")   # rolled back, nothing changed

    def test_cannot_convert_twice(self):
        lid = self._lead().data["id"]
        self.c.post(f"/api/v1/leads/{lid}/qualify/", QUAL, format="json")
        self.c.post(f"/api/v1/leads/{lid}/convert/", {}, format="json")
        self.assertEqual(self.c.post(f"/api/v1/leads/{lid}/convert/", {}, format="json").status_code, 400)

    def test_plain_put_cannot_change_status(self):
        lid = self._lead().data["id"]
        self.c.put(f"/api/v1/leads/{lid}/", {"name": "Lee", "email": "l@x.com",
                   "branch": str(self.a.id), "status": "qualified"}, format="json")
        self.assertEqual(Lead.objects.get(pk=lid).status, "new")

    def test_hr_and_employee_forbidden(self):
        for role in ("hr", "employee"):
            u = make_user(f"{role}_a", role, [self.a])
            self.assertEqual(api_client(u).get("/api/v1/leads/").status_code, 403)

    def test_finance_can_read_clients_not_write(self):
        fin = api_client(make_user("fin_a", "finance", [self.a]))
        self.assertEqual(fin.get("/api/v1/clients/").status_code, 200)
        self.assertEqual(fin.post("/api/v1/clients/", {}, format="json").status_code, 403)



OPP = {"name": "Website deal", "contact_name": "Hodan Ali", "contact_email": "hodan@sahan.test",
       "contact_phone": "+252 61 555 0101", "expected_revenue": "5000"}


class OpportunityTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("sales_a", "sales", [self.a])
        self.c = api_client(self.seller)
        res = self.c.post("/api/v1/opportunities/", OPP, format="json")
        self.assertEqual(res.status_code, 201, res.data)
        self.oid = res.data["id"]
        self.url = f"/api/v1/opportunities/{self.oid}/stage/"

    def move(self, stage, **extra):
        return self.c.post(self.url, {"stage": stage, **extra}, format="json")

    def test_defaults_to_new_stage_my_branch_and_me_as_owner(self):
        opp = Opportunity.objects.get(pk=self.oid)
        self.assertEqual((opp.stage, opp.branch_id, opp.owner_id), ("new", self.a.id, self.seller.id))

    def test_field_errors_for_contact_and_revenue(self):
        bad = {**OPP, "contact_email": "not-an-email", "contact_phone": "", "expected_revenue": "0", "contact_name": " "}
        res = self.c.post("/api/v1/opportunities/", bad, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data["errors"]) >= {"contact_email", "contact_phone", "expected_revenue", "contact_name"}, True)

    def test_owner_must_be_a_sales_user(self):
        pm = make_user("pm_a", "project_manager", [self.a])
        res = self.c.post("/api/v1/opportunities/", {**OPP, "owner": str(pm.id)}, format="json")
        self.assertEqual(res.status_code, 400)
        self.assertIn("owner", res.data["errors"])

    def test_cannot_skip_stage(self):
        res = self.move("proposition")
        self.assertEqual(res.status_code, 400)
        self.assertIn("Qualified", str(res.data["errors"]["stage"]))

    def test_can_move_back(self):
        self.move("qualified")
        self.assertEqual(self.move("new").status_code, 200)

    def test_lost_needs_reason_and_is_final(self):
        self.assertEqual(self.move("lost").status_code, 400)
        self.assertEqual(self.move("lost", reason="Budget").status_code, 200)
        self.assertEqual(self.move("qualified").status_code, 400)

    def test_approved_creates_the_customer_and_records_history(self):
        from apps.audit.models import AuditLog
        for st in ("qualified", "proposition", "approved"):
            self.assertEqual(self.move(st).status_code, 200)
        opp = Opportunity.objects.get(pk=self.oid)
        self.assertEqual(opp.probability, 100)
        self.assertEqual((opp.client.name, opp.client.email, opp.client.branch_id), ("Hodan Ali", "hodan@sahan.test", self.a.id))
        history = self.c.get(f"/api/v1/opportunities/{self.oid}/history/").data["data"]
        self.assertEqual([(h["from_stage"], h["to_stage"]) for h in history],
                         [("new", "qualified"), ("qualified", "proposition"), ("proposition", "approved")])
        self.assertEqual(history[0]["changed_by_name"], "sales_a")
        self.assertEqual(AuditLog.objects.filter(record_type="opportunity", action="status_change").count(), 3)

    def test_approved_reuses_an_existing_customer_of_the_branch(self):
        existing = Client.objects.create(name="Sahan", email="HODAN@sahan.test", branch=self.a)
        for st in ("qualified", "proposition", "approved"):
            self.move(st)
        self.assertEqual(Opportunity.objects.get(pk=self.oid).client_id, existing.id)
        self.assertEqual(Client.objects.count(), 1)

    def test_customer_email_used_in_another_branch_blocks_approval(self):
        Client.objects.create(name="Other", email="hodan@sahan.test", branch=self.b)
        for st in ("qualified", "proposition"):
            self.move(st)
        res = self.move("approved")
        self.assertEqual(res.status_code, 400)
        self.assertIn("contact_email", res.data["errors"])

    def test_cannot_leave_approved_once_quoted(self):
        from apps.sales.models import Quote
        for st in ("qualified", "proposition", "approved"):
            self.move(st)
        self.assertEqual(self.move("proposition").status_code, 200)        # no quotation yet: allowed
        self.move("approved")
        opp = Opportunity.objects.get(pk=self.oid)
        Quote.objects.create(quote_number="QT-1", client=opp.client, opportunity=opp, branch=self.a,
                             valid_until="2099-01-01")
        res = self.move("proposition")
        self.assertEqual(res.status_code, 400)
        self.assertIn("quotation", str(res.data["errors"]["stage"]))

    def test_board_columns_count_and_sum(self):
        self.c.post("/api/v1/opportunities/", {**OPP, "name": "Second", "expected_revenue": "2500"}, format="json")
        board = self.c.get("/api/v1/opportunities/board/").data["data"]
        self.assertEqual([c["stage"] for c in board["columns"]], ["new", "qualified", "proposition", "approved"])
        new = board["columns"][0]
        self.assertEqual((new["count"], float(new["expected_revenue"]), len(new["cards"])), (2, 7500.0, 2))
        self.assertEqual(set(new["cards"][0]) >= {"name", "contact_name", "expected_revenue", "stage"}, True)

    def test_other_branch_cannot_see_or_move(self):
        other = api_client(make_user("sales_b", "sales", [self.b]))
        self.assertEqual(other.get(f"/api/v1/opportunities/{self.oid}/").status_code, 404)
        self.assertEqual(other.post(self.url, {"stage": "qualified"}, format="json").status_code, 404)
        board = other.get("/api/v1/opportunities/board/").data["data"]
        self.assertEqual(sum(c["count"] for c in board["columns"]), 0)

    def test_cannot_create_in_another_branch(self):
        res = self.c.post("/api/v1/opportunities/", {**OPP, "branch": str(self.b.id)}, format="json")
        self.assertEqual(res.status_code, 400)
