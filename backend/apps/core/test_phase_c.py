import shutil
import tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from apps.branches.models import Branch
from apps.core.testing import api_client, make_user
from apps.organizations.models import Organization
from apps.recruitment.models import Candidate

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class ResumeDownloadTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        org = Organization.objects.create(name="Acme", company_code="ACME")
        self.a = Branch.objects.create(organization=org, name="A", branch_code="A")
        self.b = Branch.objects.create(organization=org, name="B", branch_code="B")
        self.hr = api_client(make_user("hr_a", "hr", [self.a]))
        self.cand = Candidate.objects.create(first_name="Sam", last_name="S", email="s@x.com", branch=self.a,
                                             resume=SimpleUploadedFile("cv.pdf", b"%PDF-1.4 cv", "application/pdf"))

    def test_resume_is_a_protected_download(self):
        data = self.hr.get(f"/api/v1/candidates/{self.cand.id}/").data
        self.assertNotIn("resume", data)                     # no public file URL
        self.assertTrue(data["has_resume"])
        res = self.hr.get(f"/api/v1/candidates/{self.cand.id}/resume/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(b"".join(res.streaming_content), b"%PDF-1.4 cv")
        self.assertIn("attachment", res["Content-Disposition"])
        hr_b = api_client(make_user("hr_b", "hr", [self.b]))
        self.assertEqual(hr_b.get(f"/api/v1/candidates/{self.cand.id}/resume/").status_code, 404)
        sales = api_client(make_user("sales_a", "sales", [self.a]))
        self.assertEqual(sales.get(f"/api/v1/candidates/{self.cand.id}/resume/").status_code, 403)
        self.assertIn(self.client.get(f"/api/v1/candidates/{self.cand.id}/resume/").status_code, (401, 403))

    def test_media_files_are_not_served_by_django(self):
        with override_settings(DEBUG=True):
            self.assertEqual(self.client.get(f"/media/{self.cand.resume.name}").status_code, 404)


class SuperAdminSelfProtectionTests(TestCase):
    def setUp(self):
        self.root = make_user("root", "super_admin", [])
        self.c = api_client(self.root)

    def put_self(self, **over):
        body = {"username": "root", "email": "root@test.com", "first_name": "", "last_name": "", **over}
        return self.c.put(f"/api/v1/users/{self.root.id}/", body, format="json")

    def test_cannot_deactivate_or_demote_yourself(self):
        res = self.put_self(is_active=False)
        self.assertEqual(res.status_code, 400)
        self.assertIn("is_active", res.data["errors"])
        res = self.put_self(role_codes=["hr"])
        self.assertIn("role_codes", res.data["errors"])
        self.root.refresh_from_db()
        self.assertTrue(self.root.is_active and self.root.is_super_admin)
        self.assertEqual(self.put_self(first_name="Amina").status_code, 200)       # normal edits still work

    def test_another_super_admin_can_still_be_deactivated(self):
        other = make_user("root2", "super_admin", [])
        res = self.c.put(f"/api/v1/users/{other.id}/", {"username": "root2", "email": "root2@test.com",
                         "is_active": False}, format="json")
        self.assertEqual(res.status_code, 200)
        other.refresh_from_db()
        self.assertFalse(other.is_active)
