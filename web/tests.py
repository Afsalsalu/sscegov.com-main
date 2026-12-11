import re
import shutil
import tempfile
from io import BytesIO

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from captcha.models import CaptchaStore
from PIL import Image
from web.forms import BannerForm, LoginForm
from web.models import Banner, CentreUserAccount


class ServiceExportModalTests(TestCase):
    def test_services_export_modal_renders_pdf_and_excel_buttons(self):
        admin = get_user_model().objects.create_user(
            username="service-export-modal-admin",
            password="test-password",
            usertype="HeadOffice",
        )
        self.client.force_login(admin)

        response = self.client.get(reverse("web:all_sections"))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('id="downloadPdfBtn"', html)
        self.assertIn('id="downloadExcelBtn"', html)
        self.assertRegex(
            html,
            r'<button type="button" id="downloadExcelBtn" class="btn btn-success"[^>]*>',
        )
        self.assertNotRegex(
            html,
            r'<button[^>]*id="downloadExcelBtn"[^>]*(?:hidden|d-none|disabled|display\s*:\s*none)',
        )
        self.assertLess(html.index('id="downloadPdfBtn"'), html.index('id="downloadExcelBtn"'))


class LoginCaptchaRefreshTests(TestCase):
    def test_login_page_renders_refresh_control_and_captcha_image(self):
        response = self.client.get(reverse("web:login_view"))

        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('data-captcha-refresh', html)
        self.assertIn('id="id_captcha_refresh"', html)
        self.assertIn('data-refresh-url="/captcha/refresh/"', html)
        self.assertIn('type="button"', html)
        self.assertIn('title="Refresh CAPTCHA"', html)
        self.assertIn('aria-label="Refresh CAPTCHA"', html)
        self.assertIn('class="captcha login-captcha-image"', html)
        self.assertIn('class="login-captcha-icon"', html)
        self.assertIn('class="ssc-login-page"', html)
        self.assertIn('logoSSC-WHITE-cut-(2).png', html)
        self.assertIn('DigitalIndia.png', html)
        self.assertIn('class="ssc-captcha-control"', html)
        self.assertIn('class="ssc-submit-button"', html)
        self.assertIn('<svg', html)
        self.assertNotIn('data-lucide="refresh-cw"', html)

    def test_refresh_invalidates_old_key_and_new_answer_accepts_login(self):
        initial_response = self.client.get(reverse("web:login_view"))
        old_key = initial_response.context["form"].fields["captcha"].widget._key
        old_store = CaptchaStore.objects.get(hashkey=old_key)

        refresh_response = self.client.get(
            reverse("captcha-refresh"),
            {"key": old_key, "_": "initial"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )

        self.assertEqual(refresh_response.status_code, 200)
        payload = refresh_response.json()
        new_key = payload["key"]
        self.assertNotEqual(new_key, old_key)
        self.assertIn(new_key, payload["image_url"])
        self.assertIn("no-store", refresh_response["Cache-Control"])
        self.assertFalse(CaptchaStore.objects.filter(hashkey=old_key).exists())
        self.assertEqual(self.client.get(payload["image_url"]).status_code, 200)

        old_form = LoginForm(
            {
                "username": "old-captcha-user",
                "password": "password",
                "captcha_0": old_key,
                "captcha_1": old_store.response,
            }
        )
        self.assertFalse(old_form.is_valid())
        self.assertIn("captcha", old_form.errors)

        new_store = CaptchaStore.objects.get(hashkey=new_key)
        get_user_model().objects.create_user(
            username="refreshed-captcha-user",
            password="password",
            usertype="centre",
        )
        login_response = self.client.post(
            reverse("web:login_view"),
            {
                "username": "refreshed-captcha-user",
                "password": "password",
                "captcha_0": new_key,
                "captcha_1": new_store.response,
            },
        )

        self.assertEqual(login_response.status_code, 302)

    def test_invalid_credentials_preserve_login_validation_flow(self):
        response = self.client.get(reverse("web:login_view"))
        captcha_key = response.context["form"].fields["captcha"].widget._key
        captcha_store = CaptchaStore.objects.get(hashkey=captcha_key)
        get_user_model().objects.create_user(
            username="invalid-login-user",
            password="correct-password",
            usertype="centre",
        )

        login_response = self.client.post(
            reverse("web:login_view"),
            {
                "username": "invalid-login-user",
                "password": "wrong-password",
                "captcha_0": captcha_key,
                "captcha_1": captcha_store.response,
            },
        )

        self.assertEqual(login_response.status_code, 200)
        self.assertContains(login_response, "Invalid username or password.")


MEDIA_TMP = tempfile.mkdtemp()


def banner_upload(name="banner.png", fmt="PNG", pad=0):
    buffer = BytesIO()
    Image.new("RGB", (20, 10), "blue").save(buffer, fmt)
    return SimpleUploadedFile(name, buffer.getvalue() + b"\0" * pad)


@override_settings(MEDIA_ROOT=MEDIA_TMP)
class BannerTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TMP, ignore_errors=True)

    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="ho", password="x", usertype="HeadOffice")
        self.franchise = User.objects.create_user(username="fr", password="x", usertype="centre")
        CentreUserAccount.objects.create(user=self.franchise, mobile=1, aadhaar_number=1, centre_phone_number=1)

    def make(self, title="Offer", **kwargs):
        return Banner.objects.create(title=title, image=banner_upload(), **kwargs)

    def test_valid_formats_accepted(self):
        for name, fmt in [("a.jpg", "JPEG"), ("a.png", "PNG"), ("a.webp", "WEBP")]:
            form = BannerForm({"display_order": 0}, {"image": banner_upload(name, fmt)})
            self.assertTrue(form.is_valid(), form.errors)

    def test_wrong_file_types_rejected(self):
        for upload in [
            SimpleUploadedFile("a.png", b"not an image"),
            banner_upload("a.gif", "GIF"),
            banner_upload("a.png", "GIF"),
            banner_upload("a.jpg", "PNG"),
        ]:
            form = BannerForm({"display_order": 0}, {"image": upload})
            self.assertFalse(form.is_valid(), upload.name)
            self.assertIn("image", form.errors)

    def test_oversize_rejected(self):
        form = BannerForm({"display_order": 0}, {"image": banner_upload(pad=5 * 1024 * 1024)})
        self.assertFalse(form.is_valid())
        self.assertIn("5 MB", str(form.errors["image"]))

    def test_admin_create_edit_replace_delete(self):
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("web:add_banner"),
            {"title": "New", "display_order": 2, "is_active": "on", "image": banner_upload()},
            follow=True,
        )
        self.assertContains(response, "Banner uploaded successfully.")
        banner = Banner.objects.get()
        first = banner.image.name

        edit_url = reverse("web:edit_banner", args=[banner.pk])
        self.assertContains(self.client.get(edit_url), "Edit Banner")
        self.assertContains(self.client.get(reverse("web:add_banner")), "Add New Banner")
        self.assertContains(self.client.get(reverse("web:banner_list")), "Disable")
        self.client.post(edit_url, {"title": "Edited", "display_order": 3, "is_active": "on"})
        banner.refresh_from_db()
        self.assertEqual((banner.title, banner.display_order, banner.image.name), ("Edited", 3, first))
        self.assertTrue(banner.is_active)
        self.client.post(edit_url, {"title": "Edited", "display_order": 3})  # switch off
        banner.refresh_from_db()
        self.assertFalse(banner.is_active)
        self.assertContains(self.client.get(reverse("web:banner_list")), "Enable")

        self.client.post(edit_url, {"title": "Edited", "display_order": 3, "image": banner_upload("b.png")})
        banner.refresh_from_db()
        self.assertNotEqual(banner.image.name, first)
        self.assertFalse(banner.image.storage.exists(first))

        delete_url = reverse("web:delete_banner", args=[banner.pk])
        self.assertEqual(self.client.get(delete_url).status_code, 405)
        self.client.post(delete_url)
        self.assertFalse(Banner.objects.exists())
        self.assertFalse(banner.image.storage.exists(banner.image.name))

    def test_franchise_and_anonymous_cannot_manage(self):
        banner = self.make()
        urls = [
            reverse("web:add_banner"),
            reverse("web:edit_banner", args=[banner.pk]),
            reverse("web:delete_banner", args=[banner.pk]),
            reverse("web:toggle_banner", args=[banner.pk]),
        ]
        for user in (self.franchise, None):
            self.client.logout()
            if user:
                self.client.force_login(user)
            for url in urls:
                response = self.client.post(url, {"title": "hack", "display_order": 0, "image": banner_upload()})
                self.assertEqual(response.status_code, 302, url)
            self.assertEqual(self.client.get(reverse("web:banner_list")).status_code, 302)
        banner.refresh_from_db()
        self.assertEqual((Banner.objects.count(), banner.title, banner.is_active), (1, "Offer", True))

    def test_toggle(self):
        banner = self.make()
        self.client.force_login(self.admin)
        url = reverse("web:toggle_banner", args=[banner.pk])
        response = self.client.post(url, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(response.json(), {"is_active": False, "message": "Banner disabled."})
        response = self.client.post(url, follow=True)
        self.assertContains(response, "Banner enabled.")
        banner.refresh_from_db()
        self.assertTrue(banner.is_active)

    def test_franchise_sees_only_active_in_order_read_only(self):
        second = self.make("Second", display_order=2)
        first = self.make("First", display_order=1)
        hidden = self.make("Hidden", is_active=False)
        self.client.force_login(self.franchise)
        response = self.client.get(reverse("web:centre_dashboard"))
        self.assertEqual(list(response.context["banners"]), [first, second])
        html = response.content.decode()
        self.assertNotIn(hidden.image.url, html)
        self.assertNotIn("/head-office/banners/", html)
        self.assertLess(html.index('id="ssc-banner"'), html.index("Total Services"))

    def test_no_carousel_without_active_banners(self):
        self.make(is_active=False)
        self.client.force_login(self.franchise)
        response = self.client.get(reverse("web:centre_dashboard"))
        self.assertContains(response, "Total Services")
        self.assertNotContains(response, "ssc-banner")


class AdminSidebarTests(TestCase):
    def sidebar_links(self, **user_fields):
        user = get_user_model().objects.create_user(password="x", **user_fields)
        self.client.force_login(user)
        html = self.client.get(reverse("web:banner_list")).content.decode()
        menu = html[html.index('id="navbar-nav"'):]
        return re.findall(r'href="([^"]+)"', menu[:menu.index("</script>")])

    def assert_home_group(self, links, names):
        urls = [reverse(name) for name in names]
        start = links.index(urls[0])
        self.assertEqual(links[start:start + len(urls)], urls)

    def test_superuser_home_group_order(self):
        links = self.sidebar_links(username="su", is_superuser=True)
        self.assert_home_group(links, [
            "web:career_list", "web:banner_list", "web:media_list",
            "web:contact_list", "web:career_list", "web:admin_complaints",
        ])

    def test_headoffice_home_group_order_and_visibility(self):
        links = self.sidebar_links(username="ho", usertype="HeadOffice")
        self.assert_home_group(links, [
            "web:career_list", "web:banner_list", "web:media_list",
            "web:contact_list", "web:career_list",
        ])
        self.assertNotIn(reverse("web:headoffice_list"), links)
        self.assertNotIn(reverse("web:admin_complaints"), links)


class HeadofficeDashboardTests(TestCase):
    def test_dashboard_renders_with_working_logout(self):
        user = get_user_model().objects.create_user(username="ho", password="x", usertype="HeadOffice")
        self.client.force_login(user)

        response = self.client.get(reverse("web:headoffice_dashboard"))

        self.assertContains(response, 'action="%s"' % reverse("web:logout_view"))
        self.client.post(reverse("web:logout_view"))
        self.assertNotIn("_auth_user_id", self.client.session)


class FranchiseLayoutTests(TestCase):
    """Centre accounts get one shared sidebar and header on every page."""

    def setUp(self):
        User = get_user_model()
        self.centre_user = User.objects.create_user(username="layout.centre", password="x", usertype="centre")
        self.admin = User.objects.create_user(username="layout.admin", password="x", usertype="HeadOffice")

    def page(self, user, name):
        self.client.force_login(user)
        return self.client.get(reverse(name)).content.decode()

    def test_centre_pages_share_the_layout(self):
        for name in ["web:state_list", "web:download_form_list", "web:ledger_search"]:
            html = self.page(self.centre_user, name)
            self.assertEqual(html.count('class="cdx-actions"'), 1, name)
            self.assertEqual(html.count('id="navbar-nav"'), 1, name)
            self.assertEqual(html.count('id="logout-form"'), 1, name)

    def test_other_roles_keep_the_previous_layout(self):
        html = self.page(self.admin, "web:state_list")
        self.assertNotIn('class="cdx-actions"', html)
        self.assertNotIn("body.cdx", html)
        self.assertEqual(html.count('id="logout-form"'), 1)
