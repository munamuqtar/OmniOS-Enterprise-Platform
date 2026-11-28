import datetime
from decimal import Decimal
from django.test import TestCase
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.crm.models import Client
from apps.organizations.models import Organization
from .models import Quote, SalesOrder

FUTURE = (datetime.date.today() + datetime.timedelta(days=30)).isoformat()
NEW = {"name": "Kaah Express", "email": "ops@kaah.test", "phone": "+252 61 222 3344"}


class QuoteWithNewCustomerTests(TestCase):
    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.seller = make_user("seller", "sales", [self.a])
        self.manager = make_user("mgr", "sales_manager", [self.a])
        self.a.manager = self.manager
        self.a.save()
        self.s = api_client(self.seller)

    def post(self, as_=None, **over):
        body = {"new_customer": NEW, "branch": str(self.a.id), "valid_until": FUTURE,
                "items": [{"description": "Delivery app", "quantity": "1", "unit": "pieces", "unit_price": "1200"}], **over}
        return (as_ or self.s).post("/api/v1/quotes/", body, format="json")

    def test_creates_the_customer_and_the_quotation_together(self):
        res = self.post()
        self.assertEqual(res.status_code, 201, res.data)
        d = res.data["data"]
        cust = Client.objects.get(email="ops@kaah.test")
        self.assertEqual((cust.name, cust.phone, cust.branch_id, cust.created_by_id), ("Kaah Express", "+252 61 222 3344", self.a.id, self.seller.id))
        self.assertEqual((str(d["client"]), d["customer_name"], d["customer_email"]), (str(cust.id), "Kaah Express", "ops@kaah.test"))
        self.assertNotIn("new_customer", d)
        # the confirmation hand-over is unchanged
        self.s.post(f"/api/v1/quotes/{d['id']}/submit/")
        self.assertEqual(api_client(self.manager).post(f"/api/v1/quotes/{d['id']}/approve/").status_code, 200)
        self.assertEqual(SalesOrder.objects.get(quote_id=d["id"]).client_id, cust.id)

    def test_invalid_lines_leave_no_customer(self):
        res = self.post(items=[{"description": "x", "quantity": "0", "unit_price": "5"}])
        self.assertEqual(res.status_code, 400)
        self.assertIn("items", res.data["errors"])
        self.assertFalse(Client.objects.exists())

    def test_a_failure_inside_the_transaction_rolls_the_customer_back(self):
        res = self.post(discount="5000")              # refused while totals are computed, after the customer was created
        self.assertEqual(res.status_code, 400)
        self.assertIn("discount", res.data["errors"])
        self.assertFalse(Client.objects.exists())
        self.assertFalse(Quote.objects.exists())

    def test_field_validation(self):
        res = self.post(new_customer={"name": " ", "email": "nope", "phone": "abc"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(set(res.data["errors"]["new_customer"]), {"name", "email", "phone"})

    def test_duplicate_email_or_name_in_the_branch_offers_the_existing_customer(self):
        existing = Client.objects.create(name="Kaah Express", email="hello@kaah.test", branch=self.a)
        res = self.post(new_customer={**NEW, "email": "HELLO@kaah.test", "name": "Kaah Ltd"})
        self.assertEqual(res.status_code, 400)
        self.assertIn("already exists: Kaah Express", res.data["errors"]["new_customer"]["email"][0])
        self.assertEqual(res.data["errors"]["existing_customer"]["id"], str(existing.id))
        res = self.post(new_customer={**NEW, "name": "kaah express"})
        self.assertIn("name", res.data["errors"]["new_customer"])
        self.assertEqual(Client.objects.count(), 1)

    def test_email_of_another_branch_is_refused_without_revealing_it(self):
        Client.objects.create(name="Other", email="ops@kaah.test", branch=self.b)
        res = self.post()
        self.assertIn("another branch", res.data["errors"]["new_customer"]["email"][0])
        self.assertNotIn("existing_customer", res.data["errors"])

    def test_cannot_send_both_or_use_it_on_an_edit(self):
        cust = Client.objects.create(name="C", email="c@x.com", branch=self.a)
        self.assertIn("client", self.post(client=str(cust.id)).data["errors"])
        qid = self.post().data["data"]["id"]
        res = self.s.put(f"/api/v1/quotes/{qid}/", {"new_customer": {**NEW, "email": "z@x.com", "name": "Z"}, "branch": str(self.a.id),
                         "valid_until": FUTURE, "items": [{"description": "x", "quantity": "1", "unit_price": "1"}]}, format="json")
        self.assertIn("new_customer", res.data["errors"])

    def test_other_branch_is_refused(self):
        self.assertEqual(self.post(branch=str(self.b.id)).status_code, 400)
        self.assertFalse(Client.objects.exists())

    def test_non_sales_users_get_403(self):
        for role in ("hr", "finance", "project_manager", "employee"):
            with self.subTest(role=role):
                self.assertEqual(self.post(as_=api_client(make_user(f"u_{role}", role, [self.a]))).status_code, 403)
        self.assertFalse(Client.objects.exists())
