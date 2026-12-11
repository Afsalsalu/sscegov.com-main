from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from captcha.models import CaptchaStore
from web.forms import LoginForm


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
