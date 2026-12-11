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


import hashlib
import hmac as hmac_lib
import json as json_lib
import re as re_lib
import tempfile
from unittest import mock

import razorpay
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from exam.models import MainExamProgress
from exam.models.user_registration import Certificate, TemporaryUser
from web.models import (AddState, CentreUserAccount, CertificateOrder,
                        CertificatePayment, DownloadForm)


User = get_user_model()


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class PublicDownloadTests(TestCase):
    def setUp(self):
        self.live = DownloadForm.objects.create(title="Open form", pdf=SimpleUploadedFile("open.pdf", b"%PDF-open"))
        self.hidden = DownloadForm.objects.create(
            title="Hidden form", pdf=SimpleUploadedFile("hidden.pdf", b"%PDF-hidden"), is_active=False)

    def url(self, form):
        return reverse("web:download_file", args=[form.pk])

    def test_anonymous_can_list_and_download_published_forms(self):
        page = self.client.get(reverse("web:download_form_list"))
        self.assertTemplateUsed(page, "web/home/download_forms.html")
        self.assertContains(page, "Open form")
        self.assertNotContains(page, "Hidden form")
        response = self.client.get(self.url(self.live))
        self.assertEqual(b"".join(response.streaming_content), b"%PDF-open")
        self.assertIn("attachment", response["Content-Disposition"])

    def test_unpublished_or_missing_files_are_not_served_anonymously(self):
        self.assertEqual(self.client.get(self.url(self.hidden)).status_code, 404)
        self.assertEqual(self.client.get(reverse("web:download_file", args=[999999])).status_code, 404)
        self.live.pdf.storage.delete(self.live.pdf.name)
        self.assertEqual(self.client.get(self.url(self.live)).status_code, 404)

    def test_centre_keeps_dashboard_page_and_sees_every_form(self):
        user = User.objects.create_user(username="dl.centre", password="x", usertype="centre")
        self.client.force_login(user)
        page = self.client.get(reverse("web:download_form_list"))
        self.assertTemplateUsed(page, "web/franchise/download_form_list.html")
        self.assertContains(page, "Hidden form")
        self.assertEqual(self.client.get(self.url(self.hidden)).status_code, 200)

    def test_anonymous_cannot_post_to_the_list(self):
        self.assertEqual(self.client.post(reverse("web:download_form_list")).status_code, 405)


def make_centre(username, mobile, **extra):
    user = User.objects.create_user(username=username, password="x", usertype="centre")
    centre = CentreUserAccount.objects.create(
        user=user, username=username, owner_centre=f"Owner {username}", mobile=mobile,
        aadhaar_number=mobile * 100, email=f"{username}@example.com", centre_phone_number=mobile,
        state="kerala", **extra)
    return user, centre


@override_settings(RAZORPAY_KEY_ID="rzp_test_key", RAZORPAY_KEY_SECRET="test-secret",
                   RAZORPAY_WEBHOOK_SECRET="hook-secret", CERTIFICATE_FEE_PAISE=37500)
class CertificateSecurityTests(TestCase):
    def setUp(self):
        self.user, self.centre = make_centre("pay.one", 9000000001)
        self.other, self.other_centre = make_centre("pay.two", 9000000002)
        self.api = razorpay.Client(auth=("rzp_test_key", "test-secret"))
        self.api.order = mock.Mock()
        self.api.payment = mock.Mock()
        self.api.order.create.return_value = {"id": "order_1"}
        patcher = mock.patch("web.certificate_payments.razorpay_client", return_value=self.api)
        patcher.start()
        self.addCleanup(patcher.stop)

    # helpers
    def order(self):
        self.client.force_login(self.user)
        return self.client.post(reverse("web:certificate_payment_order"))

    def payment(self, **changes):
        data = {"id": "pay_1", "order_id": "order_1", "amount": 37500, "currency": "INR", "status": "captured"}
        data.update(changes)
        self.api.payment.fetch.return_value = data
        return data

    def confirm(self, order_id="order_1", payment_id="pay_1", signature=None):
        if signature is None:
            signature = hmac_lib.new(b"test-secret", f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()
        return self.client.post(
            reverse("web:centre_certificate_payment"),
            json_lib.dumps({"razorpay_order_id": order_id, "razorpay_payment_id": payment_id,
                            "razorpay_signature": signature}),
            content_type="application/json")

    def assert_unpaid(self):
        self.centre.refresh_from_db()
        self.assertFalse(self.centre.certificate_paid)
        self.assertEqual(CertificatePayment.objects.count(), 0)

    # access
    def test_anonymous_is_sent_to_login(self):
        names = ["web:main_certificate", "web:centre_certificate", "web:tec_certificate",
                 "web:centre_certificate_view", "web:centre_certificate_download",
                 "web:certificate_payment_order", "web:centre_certificate_payment", "web:payment_success",
                 "exam:main_certificate", "exam:certificate_view", "exam:certificate_payment"]
        for name in names:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn("login", response["Location"], name)

    def test_unpaid_cannot_view_or_generate(self):
        self.client.force_login(self.user)
        with mock.patch("web.views.pdfkit.from_string") as render_pdf:
            for name in ["web:main_certificate", "web:centre_certificate_view", "web:centre_certificate_download"]:
                self.assertRedirects(self.client.get(reverse(name)), reverse("web:centre_certificate"),
                                     fetch_redirect_response=False)
            render_pdf.assert_not_called()
        self.assertContains(self.client.get(reverse("web:centre_certificate")), "Payment pending")

    def test_each_user_only_ever_gets_their_own_certificate(self):
        self.other_centre.certificate_paid = True
        self.other_centre.save()
        self.client.force_login(self.user)
        url = reverse("web:main_certificate") + f"?id={self.other_centre.pk}"
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.other)
        self.assertContains(self.client.get(reverse("web:main_certificate")), "Owner pay.two")

    # order
    def test_order_is_stored_once_with_the_configured_fee(self):
        first, second = self.order().json(), self.order().json()
        self.assertEqual(first, second)
        self.assertEqual(self.api.order.create.call_count, 1)
        order = CertificateOrder.objects.get()
        self.assertEqual((order.user, order.amount, order.currency), (self.user, 37500, "INR"))

    @override_settings(CERTIFICATE_FEE_PAISE=None)
    def test_no_fee_configured_means_no_online_payment(self):
        with mock.patch.dict("os.environ", {"CERTIFICATE_FEE_PAISE": ""}):
            self.assertEqual(self.order().status_code, 400)
        self.api.order.create.assert_not_called()

    def test_exam_candidate_can_only_order_after_passing(self):
        user = User.objects.create_user(username="candidate", password="x")
        TemporaryUser.objects.create(user=user, name="C", mobile="9000000009", email="c@example.com",
                                     aadhaar_number="999999999999")
        self.client.force_login(user)
        self.assertEqual(self.client.post(reverse("web:certificate_payment_order")).status_code, 400)
        MainExamProgress.objects.create(user=user, status="Passed")
        self.assertEqual(self.client.post(reverse("web:certificate_payment_order")).status_code, 200)

    # verification
    def test_invalid_signature_is_rejected(self):
        self.order()
        self.payment()
        self.assertEqual(self.confirm(signature="0" * 64).status_code, 400)
        self.api.payment.fetch.assert_not_called()
        self.assert_unpaid()

    def test_unknown_or_another_users_order_is_rejected(self):
        self.order()
        self.payment(order_id="order_x")
        self.assertEqual(self.confirm(order_id="order_x").status_code, 400)
        self.payment()
        self.client.force_login(self.other)
        self.assertEqual(self.confirm().status_code, 400)
        self.assert_unpaid()

    def test_payment_for_a_different_order_amount_or_currency_is_rejected(self):
        self.order()
        for change in [{"order_id": "order_9"}, {"amount": 100}, {"currency": "USD"}]:
            self.payment(**change)
            self.assertEqual(self.confirm().status_code, 400, change)
        self.assert_unpaid()

    def test_pending_or_failed_payment_does_not_unlock(self):
        self.order()
        for status, expected in [("created", "pending"), ("authorized", "pending"), ("failed", "failed")]:
            self.payment(status=status)
            self.assertEqual(self.confirm().json()["status"], expected)
        self.api.payment.fetch.side_effect = ConnectionError
        self.assertEqual(self.confirm().json()["status"], "pending")
        self.assert_unpaid()

    def test_verified_payment_unlocks_once(self):
        self.order()
        self.payment()
        self.assertTrue(self.confirm().json()["success"])
        self.assertTrue(self.confirm().json()["success"])
        self.centre.refresh_from_db()
        self.assertTrue(self.centre.certificate_paid)
        self.assertEqual(CertificatePayment.objects.get().amount, 375)
        self.assertContains(self.client.get(reverse("web:main_certificate")), "Owner pay.one")

    def test_exam_certificate_needs_payment_and_is_created_once(self):
        candidate = TemporaryUser.objects.create(user=self.user, name="C", mobile="9000000009",
                                                 email="c@example.com", aadhaar_number="999999999999")
        self.client.force_login(self.user)
        self.assertRedirects(self.client.get(reverse("exam:main_certificate")), reverse("exam:dashboard"),
                             fetch_redirect_response=False)
        self.order()
        self.payment()
        self.confirm()
        self.confirm()
        self.assertEqual(Certificate.objects.filter(user=candidate).count(), 1)
        self.assertEqual(self.client.get(reverse("exam:main_certificate")).status_code, 200)

    # webhook
    def hook(self, payment, signature=None):
        body = json_lib.dumps({"event": "payment.captured", "payload": {"payment": {"entity": payment}}})
        if signature is None:
            signature = hmac_lib.new(b"hook-secret", body.encode(), hashlib.sha256).hexdigest()
        self.client.logout()
        return self.client.post(reverse("web:razorpay_webhook"), body, content_type="application/json",
                                HTTP_X_RAZORPAY_SIGNATURE=signature)

    def test_webhook_checks_signature_and_amount(self):
        self.order()
        self.assertEqual(self.hook(self.payment(), signature="bad").status_code, 400)
        self.assertEqual(self.hook(self.payment(amount=100)).status_code, 200)
        self.assert_unpaid()

    def test_replayed_webhook_and_callback_process_once(self):
        self.order()
        data = self.payment()
        self.assertEqual(self.hook(data).status_code, 200)
        self.assertEqual(self.hook(data).status_code, 200)
        self.client.force_login(self.user)
        self.assertTrue(self.confirm().json()["success"])
        self.assertEqual(CertificatePayment.objects.count(), 1)

    def test_secret_never_reaches_the_page(self):
        self.client.force_login(self.user)
        page = self.client.get(reverse("web:centre_certificate"))
        self.assertContains(page, "certificate-pay")
        self.assertNotContains(page, "test-secret")
        self.assertNotContains(page, "hook-secret")


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class IndiaMapTests(TestCase):
    # LGD codes of the 28 states and 8 union territories
    CODES = set(range(1, 25)) | {27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38}

    def test_every_state_and_union_territory_is_drawn_and_cards_still_link(self):
        user = User.objects.create_user(username="map.centre", password="x", usertype="centre")
        state = AddState.objects.create(state_name="Kerala", logo=SimpleUploadedFile("k.png", b"x"))
        self.client.force_login(user)
        response = self.client.get(reverse("web:state_list"))
        html = response.content.decode()
        self.assertEqual({int(code) for code in re_lib.findall(r'data-lgd="(\d+)"', html)}, self.CODES)
        self.assertContains(response, reverse("web:state_detail", args=[state.slug]))
