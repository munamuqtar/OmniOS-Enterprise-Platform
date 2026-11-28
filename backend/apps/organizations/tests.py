import io
import shutil
import tempfile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient
from apps.audit.models import AuditLog
from apps.core.testing import api_client, make_user
from .models import Organization

MEDIA = tempfile.mkdtemp()


def image(name="logo.png", fmt="PNG", size=(40, 20)):
    buf = io.BytesIO()
    Image.new("RGB", size, "navy").save(buf, fmt)
    return SimpleUploadedFile(name, buf.getvalue(), content_type=f"image/{fmt.lower()}")


@override_settings(MEDIA_ROOT=MEDIA)
class BrandingTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.anon = APIClient()
        self.admin = api_client(make_user("root", "super_admin", []))

    def test_works_anonymously_without_an_organization(self):
        res = self.anon.get("/api/v1/branding/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["data"], {"name": None, "logo_url": None})

    def test_returns_only_name_and_logo_path(self):
        Organization.objects.create(name="Horizon Group", company_code="HZN", email="secret@horizon.test",
                                    logo=image())
        res = self.anon.get("/api/v1/branding/")
        data = res.json()["data"]
        self.assertEqual(set(data), {"name", "logo_url"})
        self.assertEqual(data["name"], "Horizon Group")
        self.assertRegex(data["logo_url"], r"^/media/logos/logo[^/]*\.png$")

    def test_a_bad_token_does_not_break_it_and_reads_are_not_audited(self):
        Organization.objects.create(name="Horizon Group", company_code="HZN")
        before = AuditLog.objects.count()
        c = APIClient()
        c.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
        self.assertEqual(c.get("/api/v1/branding/").status_code, 200)
        self.assertEqual(AuditLog.objects.count(), before)

    def test_read_only(self):
        self.assertEqual(self.anon.post("/api/v1/branding/", {}).status_code, 405)

    def test_logo_upload_is_stored_under_media_logos_and_shown_in_branding(self):
        res = self.admin.post("/api/v1/organizations/", {"name": "Horizon", "company_code": "HZN",
                              "logo": image("brand.webp", "WEBP")}, format="multipart")
        self.assertEqual(res.status_code, 201, res.data)
        org = Organization.objects.get()
        self.assertTrue(org.logo.name.startswith("logos/"))
        self.assertEqual(self.anon.get("/api/v1/branding/").json()["data"]["logo_url"], f"/media/{org.logo.name}")


@override_settings(MEDIA_ROOT=MEDIA)
class LogoValidationTests(TestCase):
    def setUp(self):
        self.admin = api_client(make_user("root", "super_admin", []))

    def post(self, logo):
        return self.admin.post("/api/v1/organizations/", {"name": "Horizon", "company_code": "HZN", "logo": logo},
                               format="multipart")

    def test_png_and_jpg_are_accepted(self):
        self.assertEqual(self.post(image("a.jpg", "JPEG")).status_code, 201)

    def test_other_image_types_are_rejected_with_a_field_error(self):
        res = self.post(image("a.gif", "GIF"))
        self.assertEqual(res.status_code, 400)
        self.assertIn("logo", res.data["errors"])

    def test_non_images_are_rejected(self):
        res = self.post(SimpleUploadedFile("a.png", b"not an image", content_type="image/png"))
        self.assertEqual(res.status_code, 400)
        self.assertIn("logo", res.data["errors"])

    def test_larger_than_2_mb_is_rejected(self):
        big = image("big.png", "PNG", size=(1600, 1600))
        big = SimpleUploadedFile("big.png", big.read() + b"\0" * (2 * 1024 * 1024), content_type="image/png")
        res = self.post(big)
        self.assertEqual(res.status_code, 400)
        self.assertIn("2 MB", str(res.data["errors"]["logo"]))
