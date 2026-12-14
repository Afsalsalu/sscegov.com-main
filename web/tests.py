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


# ---- Service details / how-to guide ----
import io as _io
import shutil as _shutil
import tempfile as _tempfile

from django.core.files.uploadedfile import SimpleUploadedFile as _Upload
from django.test import TestCase as _TestCase, override_settings as _override
from django.urls import reverse as _reverse
from PIL import Image as _Image

from web.models import AddState as _AddState, StateService as _StateService, StateServiceStep as _Step

_MEDIA = _tempfile.mkdtemp()
_User = get_user_model()


def _png(name="c.png", fmt="PNG"):
    buf = _io.BytesIO()
    _Image.new("RGB", (20, 20), "red").save(buf, fmt)
    return _Upload(name, buf.getvalue(), content_type="image/png")


@_override(MEDIA_ROOT=_MEDIA)
class ServiceDetailsTests(_TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        _shutil.rmtree(_MEDIA, ignore_errors=True)

    def setUp(self):
        self.admin = _User.objects.create_user(username="ho", password="pw12345!x", usertype="HeadOffice")
        self.other = _User.objects.create_user(username="st", password="pw12345!x", usertype="State")
        self.state = _AddState.objects.create(state_name="Kerala", logo=_png("l.png"))
        self.client.force_login(self.admin)
        self.add_url = _reverse("web:add_service_for_state", args=[self.state.slug])

    def _post(self, url, **extra):
        data = {"service_name": "PAN", "service_link": "https://a.com", "service_logo": _png("logo.png")}
        data.update(extra)
        return self.client.post(url, data)

    def test_create_with_details_and_order(self):
        r = self._post(self.add_url, description="Line1\n\nLine2", cover_image=_png(),
                       steps=["First", "  ", "Second", "Third"])
        self.assertEqual(r.status_code, 302)
        s = _StateService.objects.get()
        self.assertEqual([x.text for x in s.steps.all()], ["First", "Second", "Third"])
        self.assertTrue(s.cover_image)

    def test_create_without_details(self):
        self.assertEqual(self._post(self.add_url).status_code, 302)
        d = self.client.get(_reverse("web:stateservice_details", args=[_StateService.objects.get().pk])).json()
        self.assertEqual((d["steps"], d["description"], d["cover_image"]), ([], "", ""))

    def test_reorder_edit_and_replace_cover(self):
        self._post(self.add_url, cover_image=_png(), steps=["a", "b", "c"])
        s = _StateService.objects.get()
        old = s.cover_image.path
        url = _reverse("web:stateservice_update", args=[s.pk])
        r = self.client.post(url, {"service_name": "PAN", "steps": ["c", "a"], "cover_image": _png("n.png")})
        self.assertEqual(r.status_code, 302)
        s.refresh_from_db()
        self.assertEqual([x.text for x in s.steps.all()], ["c", "a"])
        import os
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(s.cover_image.path))
        self.assertTrue(s.service_logo)  # logo preserved when not re-uploaded

    def test_invalid_cover_rejected(self):
        bad = _Upload("x.gif", b"GIF89a", content_type="image/gif")
        r = self._post(self.add_url, cover_image=bad)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(_StateService.objects.count(), 0)

    def test_delete_cascades_steps_and_cover(self):
        self._post(self.add_url, cover_image=_png(), steps=["a"])
        s = _StateService.objects.get()
        path = s.cover_image.path
        self.client.post(_reverse("web:stateservice_delete", args=[s.pk]))
        self.assertEqual(_Step.objects.count(), 0)
        import os
        self.assertFalse(os.path.exists(path))

    def test_details_isolated_per_service(self):
        self._post(self.add_url, steps=["only-a"])
        a = _StateService.objects.get()
        self._post(self.add_url, service_name="B", steps=["only-b"])
        b = _StateService.objects.get(service_name="B")
        self.assertEqual(self.client.get(_reverse("web:stateservice_details", args=[a.pk])).json()["steps"], ["only-a"])
        self.assertEqual(self.client.get(_reverse("web:stateservice_details", args=[b.pk])).json()["steps"], ["only-b"])

    def test_permissions(self):
        s = _StateService.objects.create(state=self.state, service_name="X", service_logo="x.png")
        self.client.logout()
        self.assertEqual(self.client.get(_reverse("web:stateservice_details", args=[s.pk])).status_code, 302)
        self.assertEqual(self.client.post(self.add_url, {"service_name": "Z"}).status_code, 302)
        self.client.force_login(self.other)
        # read-only details are open to any logged-in user ...
        self.assertEqual(self.client.get(_reverse("web:stateservice_details", args=[s.pk])).status_code, 200)
        # ... but editing stays restricted
        self.assertEqual(self.client.post(_reverse("web:stateservice_update", args=[s.pk]), {"service_name": "Z"}).status_code, 302)
        self.assertEqual(self.client.post(_reverse("web:stateservice_delete", args=[s.pk])).status_code, 302)
        self.assertEqual(self.client.post(self.add_url, {"service_name": "Z"}).status_code, 302)
        self.assertEqual(_StateService.objects.get().service_name, "X")

    def test_list_page_renders_icon_per_card(self):
        for i in range(5):
            _StateService.objects.create(state=self.state, service_name=f"S{i}", service_logo="x.png")
        r = self.client.get(_reverse("web:stateservice_by_state", args=[self.state.slug]))
        self.assertEqual(r.content.decode().count('<button type="button" class="svc-info-btn"'), 5)


# ---- Create New Centre ----
@_override(MEDIA_ROOT=_MEDIA)
class AddCentreAdminTests(_TestCase):
    def setUp(self):
        self.admin = _User.objects.create_user(username="ho2", password="pw12345!x", usertype="HeadOffice")
        self.client.force_login(self.admin)
        self.url = _reverse("web:add_centre_admin")

    def _data(self, **kw):
        d = dict(owner_centre="Owner", mobile="9876501234", aadhaar_number="123456789012",
                 email="c1@example.com", centre_phone_number="9876501234", state="kerala",
                 district="Ernakulam", taluk="Kochi", pin_code="682001", location="x",
                 centre_name="C", address="a", pan_card_number="ABCDE1234F", is_active="on")
        d.update(kw)
        return d

    def test_create_with_all_uploads(self):
        from web.models import CentreUserAccount as C
        r = self.client.post(self.url, self._data(photo=_png("p.png"), aadhaar_front_side_uploading=_png("f.png"),
                             aadhaar_back_side_uploading=_png("b.png"), pan_card_uploading=_png("pan.png")))
        self.assertEqual(r.status_code, 302)
        c = C.objects.get()
        self.assertTrue(c.photo and c.aadhaar_front_side_uploading and c.aadhaar_back_side_uploading and c.pan_card_uploading)
        self.assertEqual(c.user.usertype, "centre")
        self.assertEqual(c.created_by, self.admin)

    def test_create_without_optional_uploads(self):
        from web.models import CentreUserAccount as C
        self.assertEqual(self.client.post(self.url, self._data()).status_code, 302)
        self.assertEqual(C.objects.count(), 1)

    def test_invalid_upload_rerenders_with_values_and_no_user(self):
        from web.models import CentreUserAccount as C
        n = _User.objects.count()
        bad = _Upload("p.png", b"not an image", content_type="image/png")
        r = self.client.post(self.url, self._data(photo=bad))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Owner")
        self.assertEqual((C.objects.count(), _User.objects.count()), (0, n))

    def test_failed_save_rolls_back_user(self):
        from unittest import mock
        from web.models import CentreUserAccount as C
        n = _User.objects.count()
        from django.db import DatabaseError
        with mock.patch.object(C, "save", side_effect=DatabaseError("boom")):
            with self.assertLogs("web.views", level="ERROR"):
                r = self.client.post(self.url, self._data())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(_User.objects.count(), n)
        self.assertContains(r, "Something went wrong while saving.")
        self.assertNotContains(r, "boom")  # no raw DB/Python message leaks

    def test_anonymous_blocked(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.url, self._data()).status_code, 302)
        self.assertEqual(_User.objects.filter(email="c1@example.com").count(), 0)


@_override(MEDIA_ROOT=_MEDIA)
class AddCentreValidationTests(AddCentreAdminTests):
    """Field-level validation for Create New Centre (inherits helpers + setUp)."""

    def _errors(self, r):
        return {k: [str(e) for e in v] for k, v in r.context["form"].errors.items()}

    def test_empty_form_gives_field_errors_not_500(self):
        r = self.client.post(self.url, {})
        self.assertEqual(r.status_code, 200)
        e = self._errors(r)
        self.assertEqual(e["owner_centre"], ["Owner centre is required."])
        for f in ("mobile", "aadhaar_number", "email", "centre_phone_number", "state", "district", "location"):
            self.assertIn(f, e)
        self.assertContains(r, "Unable to save the centre. Please check the entered information.")

    def test_invalid_values(self):
        r = self.client.post(self.url, self._data(email="nope", mobile="123", aadhaar_number="12",
                                                  pan_card_number="BAD", district="", pin_code="12",
                                                  alternative_mobile="55"))
        self.assertEqual(r.status_code, 200)
        e = self._errors(r)
        self.assertEqual(e["email"], ["Enter a valid email address."])
        self.assertEqual(e["mobile"], ["Enter a valid mobile number."])
        self.assertEqual(e["aadhaar_number"], ["Enter a valid Aadhaar number."])
        self.assertEqual(e["pan_card_number"], ["Enter a valid PAN number."])
        self.assertEqual(e["district"], ["District is required."])
        self.assertEqual(e["alternative_mobile"], ["Enter a valid mobile number."])
        self.assertEqual(r.context["form"]["email"].value(), "nope")  # input preserved

    def test_non_numeric_mobile_message(self):
        r = self.client.post(self.url, self._data(mobile="abc"))
        self.assertEqual(self._errors(r)["mobile"], ["Enter a valid mobile number."])

    def test_duplicate_email_and_mobile(self):
        from web.models import CentreUserAccount as C
        self.assertEqual(self.client.post(self.url, self._data()).status_code, 302)
        r = self.client.post(self.url, self._data(email="C1@Example.com"))
        e = self._errors(r)
        self.assertEqual(e["email"], ["This email address is already registered."])
        self.assertEqual(e["mobile"], ["This mobile number is already in use."])
        self.assertEqual(C.objects.count(), 1)

    def test_invalid_file_types_reported_per_field(self):
        txt = _Upload("a.txt", b"hello", content_type="text/plain")
        bad = _Upload("b.png", b"not image", content_type="image/png")
        r = self.client.post(self.url, self._data(aadhaar_front_side_uploading=txt, aadhaar_back_side_uploading=bad))
        e = self._errors(r)
        self.assertIn("aadhaar_front_side_uploading", e)
        self.assertEqual(e["aadhaar_back_side_uploading"], ["Please upload a valid image."])
        self.assertNotIn("photo", e)
        self.assertEqual(sorted(r.context["reselect_files"]), sorted(
            [r.context["form"].fields[n].label for n in ("aadhaar_front_side_uploading", "aadhaar_back_side_uploading")]))

    def test_valid_pan_is_uppercased_and_dadra_state_allowed(self):
        from web.models import CentreUserAccount as C
        r = self.client.post(self.url, self._data(pan_card_number="abcde1234f",
                             state="dadra&Nagarhavelianddaman&diu"))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(C.objects.get().pan_card_number, "ABCDE1234F")

    def test_optional_pan_and_pin_may_be_empty(self):
        r = self.client.post(self.url, self._data(pan_card_number="", pin_code=""))
        self.assertEqual(r.status_code, 302)

    def test_edit_page_still_works_and_allows_own_values(self):
        from web.models import CentreUserAccount as C
        self.client.post(self.url, self._data())
        c = C.objects.get()
        edit = _reverse("web:edit_centre_user", args=[c.pk]) if False else None
        form = __import__("web.forms", fromlist=["CentreUserForm"]).CentreUserForm(
            data=self._data(), instance=c)
        self.assertTrue(form.is_valid(), form.errors)  # own email/mobile are not "duplicates"


@_override(MEDIA_ROOT=_MEDIA)
class FranchiseServiceDetailsTests(_TestCase):
    def setUp(self):
        self.state = _AddState.objects.create(state_name="Kerala", logo=_png("l.png"))
        self.a = _StateService.objects.create(state=self.state, service_name="Alpha", service_logo="x.png",
                                              service_link="https://a.example", description="About A")
        self.b = _StateService.objects.create(state=self.state, service_name="Beta", service_logo="y.png")
        _Step.objects.create(service=self.a, position=0, text="one")
        _Step.objects.create(service=self.a, position=1, text="two")
        self.centre = _User.objects.create_user(username="ctr", password="pw12345!x", usertype="centre")
        self.client.force_login(self.centre)
        self.url = _reverse("web:state_detail", kwargs={"slug": self.state.slug})

    def test_icon_on_every_card_and_arrow_link_kept(self):
        html = self.client.get(self.url).content.decode()
        self.assertEqual(html.count('<button type="button" class="svc-info-btn"'), 2)
        self.assertIn('title="View Service Details"', html)
        self.assertIn('class="st-card" href="https://a.example"', html)  # existing link untouched
        self.assertIn("st-arrow", html)
        self.assertIn('id="svcModal"', html)
        self.assertIn(_reverse("web:stateservice_details", args=[self.a.pk]), html)
        self.assertIn(_reverse("web:stateservice_details", args=[self.b.pk]), html)

    def test_franchise_user_reads_correct_details(self):
        d = self.client.get(_reverse("web:stateservice_details", args=[self.a.pk])).json()
        self.assertEqual((d["name"], d["description"], d["steps"]), ("Alpha", "About A", ["one", "two"]))
        d = self.client.get(_reverse("web:stateservice_details", args=[self.b.pk])).json()
        self.assertEqual((d["steps"], d["description"], d["cover_image"]), ([], "", ""))

    def test_details_query_count_is_constant(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        # Prime the session: the first request after login also triggers the
        # throttled centre-activity update (see web/middleware_login_activity.py).
        self.client.get(_reverse("web:stateservice_details", args=[self.a.pk]))
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(_reverse("web:stateservice_details", args=[self.a.pk]))
        self.assertLessEqual(len(ctx), 4)

    def test_franchise_user_cannot_edit(self):
        r = self.client.post(_reverse("web:stateservice_update", args=[self.a.pk]), {"service_name": "Hacked"})
        self.assertEqual(r.status_code, 302)
        self.a.refresh_from_db()
        self.assertEqual(self.a.service_name, "Alpha")

    def test_head_office_listing_still_has_icons_via_shared_modal(self):
        ho = _User.objects.create_user(username="ho3", password="pw12345!x", usertype="HeadOffice")
        self.client.force_login(ho)
        html = self.client.get(_reverse("web:stateservice_by_state", args=[self.state.slug])).content.decode()
        self.assertEqual(html.count('<button type="button" class="svc-info-btn"'), 2)
        self.assertIn('id="svcModal"', html)


# ---- Download forms: state + service availability ----
from web.models import CentreUserAccount as _Centre, DownloadForm as _DF

_PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def _pdf(name="form.pdf", data=_PDF):
    return _Upload(name, data, content_type="application/pdf")


@_override(MEDIA_ROOT=_MEDIA)
class DownloadFormAvailabilityTests(_TestCase):
    def setUp(self):
        self.kerala = _AddState.objects.create(state_name="Kerala", logo=_png("k.png"))
        self.ap = _AddState.objects.create(state_name="Andhra Pradesh", logo=_png("a.png"))
        mk = lambda st, n: _StateService.objects.create(state=st, service_name=n, service_logo="x.png")
        self.k_pan, self.k_bill = mk(self.kerala, "PAN"), mk(self.kerala, "Bill Payments")
        self.a_pan, self.a_tax = mk(self.ap, "pan"), mk(self.ap, "Tax")  # 'pan' differs in case
        self.ho = _User.objects.create_user(username="hoX", password="pw12345!x", usertype="HeadOffice")
        self.kc = self._centre("kc", "kerala", "9000000001")
        self.ac = self._centre("ac", "andhrapradesh", "9000000002")
        mkf = lambda t, **kw: self._form(t, **kw)
        self.f_all = mkf("AllAll")
        self.f_all_pan = mkf("AllStates-PAN", all_services=False, services=[self.k_pan])
        self.f_ker_all = mkf("Kerala-AllSvc", all_states=False, states=[self.kerala])
        self.f_ker_bill = mkf("Kerala-Bill", all_states=False, all_services=False, states=[self.kerala], services=[self.k_bill])
        self.f_ap_tax = mkf("AP-Tax", all_states=False, all_services=False, states=[self.ap], services=[self.a_tax])

    def _centre(self, username, state, mobile):
        u = _User.objects.create_user(username=username, password="pw12345!x", usertype="centre")
        _Centre.objects.create(user=u, owner_centre=username, mobile=mobile, aadhaar_number="123456789012",
                               email=f"{username}@e.com", centre_phone_number=mobile, state=state, location="x")
        return u

    def _form(self, title, all_states=True, all_services=True, states=(), services=()):
        f = _DF.objects.create(title=title, pdf=_pdf(f"{title}.pdf"), all_states=all_states, all_services=all_services)
        f.states.set(states); f.services.set(services)
        return f

    def _titles(self, user, **params):
        self.client.force_login(user)
        r = self.client.get(_reverse("web:download_form_list"), params)
        self.assertEqual(r.status_code, 200)
        return {f.title for f in r.context["download_forms"]}, r

    # 1-4: the four combinations, seen by a Kerala centre
    def test_all_states_all_services(self):
        self.assertIn("AllAll", self._titles(self.kc)[0])
        self.assertIn("AllAll", self._titles(self.ac)[0])

    def test_all_states_selected_services(self):
        k, _ = self._titles(self.kc)
        a, _ = self._titles(self.ac)
        self.assertIn("AllStates-PAN", k)
        self.assertIn("AllStates-PAN", a)  # AP offers 'pan' -> matched by name, case-insensitively

    def test_selected_states_all_services(self):
        self.assertIn("Kerala-AllSvc", self._titles(self.kc)[0])
        self.assertNotIn("Kerala-AllSvc", self._titles(self.ac)[0])

    def test_selected_states_selected_services(self):
        k, _ = self._titles(self.kc)
        a, _ = self._titles(self.ac)
        self.assertIn("Kerala-Bill", k); self.assertNotIn("Kerala-Bill", a)
        self.assertIn("AP-Tax", a); self.assertNotIn("AP-Tax", k)

    # 5-6: eligibility and filters together
    def test_service_filter_and_state_cannot_be_overridden(self):
        t, r = self._titles(self.kc, service="Bill Payments")
        self.assertEqual(t, {"AllAll", "Kerala-AllSvc", "Kerala-Bill"})
        t, _ = self._titles(self.kc, service="pan")  # case-insensitive
        self.assertEqual(t, {"AllAll", "AllStates-PAN", "Kerala-AllSvc"})
        # another state's service / state param are ignored -> not widened
        t, r = self._titles(self.kc, service="Tax", state=self.ap.pk)
        self.assertNotIn("AP-Tax", t)
        self.assertEqual(r.context["selected_service"], "")
        self.assertEqual(r.context["centre_state"], self.kerala)
        self.assertEqual(sorted(r.context["filter_services"]), ["Bill Payments", "PAN"])

    # 7: direct URL cannot bypass
    def test_direct_download_blocked_outside_eligibility(self):
        self.client.force_login(self.kc)
        self.assertEqual(self.client.get(_reverse("web:download_file", args=[self.f_ap_tax.pk])).status_code, 404)
        r = self.client.get(_reverse("web:download_file", args=[self.f_ker_bill.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(b"".join(r.streaming_content)[:5], b"%PDF-")
        self.assertIn("Kerala-Bill", r["Content-Disposition"])
        self.assertEqual(r["Content-Type"], "application/pdf")

    def test_anonymous_only_unrestricted(self):
        self.client.logout()
        self.assertEqual(self.client.get(_reverse("web:download_file", args=[self.f_all.pk])).status_code, 200)
        for f in (self.f_all_pan, self.f_ker_all, self.f_ker_bill):
            self.assertEqual(self.client.get(_reverse("web:download_file", args=[f.pk])).status_code, 404)
        r = self.client.get(_reverse("web:download_form_list"))
        self.assertEqual({f.title for f in r.context["download_forms"]}, {"AllAll"})

    def test_head_office_can_download_everything(self):
        self.client.force_login(self.ho)
        self.assertEqual(self.client.get(_reverse("web:download_file", args=[self.f_ap_tax.pk])).status_code, 200)

    # 8: existing record keeps working after the migration default (All/All)
    def test_legacy_default_is_all_all(self):
        f = _DF.objects.create(title="legacy", pdf=_pdf("legacy.pdf"))
        self.assertTrue(f.all_states and f.all_services)
        self.assertIn("legacy", self._titles(self.kc)[0])

    # 9: add / edit / delete
    def test_add_edit_delete(self):
        self.client.force_login(self.ho)
        add = _reverse("web:add_downloadform")
        r = self.client.post(add, {"title": "New", "pdf": _pdf("n.pdf"), "state_scope": "selected",
                                   "states": [self.kerala.pk, self.ap.pk], "service_scope": "selected",
                                   "services": [self.k_pan.pk]})
        self.assertEqual(r.status_code, 302)
        f = _DF.objects.get(title="New")
        self.assertEqual((f.all_states, f.all_services), (False, False))
        self.assertEqual(set(f.states.all()), {self.kerala, self.ap}); self.assertEqual(list(f.services.all()), [self.k_pan])
        old_path = f.pdf.path
        edit = _reverse("web:edit_downloadform", args=[f.pk])
        # edit without a new file keeps the existing PDF; switching to All clears mappings
        r = self.client.post(edit, {"title": "New2", "state_scope": "all", "service_scope": "all"})
        self.assertEqual(r.status_code, 302)
        f.refresh_from_db()
        self.assertEqual((f.title, f.pdf.path), ("New2", old_path))
        self.assertEqual((f.states.count(), f.services.count(), f.all_states, f.all_services), (0, 0, True, True))
        # replacing the file removes the old one
        r = self.client.post(edit, {"title": "New2", "pdf": _pdf("r.pdf"), "state_scope": "all", "service_scope": "all"})
        self.assertEqual(r.status_code, 302)
        import os
        f.refresh_from_db()
        self.assertFalse(os.path.exists(old_path)); self.assertTrue(os.path.exists(f.pdf.path))
        self.client.get(_reverse("web:delete_downloadform", args=[f.pk]))
        self.assertFalse(_DF.objects.filter(pk=f.pk).exists())

    # 10: inline validation
    def test_validation_errors_inline_and_values_kept(self):
        self.client.force_login(self.ho)
        add = _reverse("web:add_downloadform")
        r = self.client.post(add, {})
        e = {k: [str(x) for x in v] for k, v in r.context["form"].errors.items()}
        self.assertEqual(r.status_code, 200)
        self.assertEqual(e["title"], ["Form title is required."])
        self.assertEqual(e["pdf"], ["Please upload a PDF file."])
        r = self.client.post(add, {"title": "T", "pdf": _pdf("x.txt"), "state_scope": "selected", "service_scope": "selected"})
        e = {k: [str(x) for x in v] for k, v in r.context["form"].errors.items()}
        self.assertEqual(e["pdf"], ["Upload a PDF file (.pdf)."])
        self.assertEqual(e["states"], ["Select at least one state."])
        self.assertEqual(e["services"], ["Select at least one service."])
        self.assertEqual(r.context["form"]["title"].value(), "T")
        r = self.client.post(add, {"title": "T", "pdf": _pdf("fake.pdf", b"not a pdf"), "state_scope": "all", "service_scope": "all"})
        self.assertEqual([str(x) for x in r.context["form"].errors["pdf"]], ["This file is not a valid PDF."])
        self.assertEqual(_DF.objects.filter(title="T").count(), 0)

    def test_admin_list_search_and_filters_combine(self):
        self.client.force_login(self.ho)
        url = _reverse("web:downloadform_list")
        titles = lambda **p: {f.title for f in self.client.get(url, p).context["download_forms"]}
        self.assertEqual(titles(q="AP-"), {"AP-Tax"})
        self.assertEqual(titles(state=self.ap.pk, service="Tax"), {"AllAll", "AP-Tax"})
        self.assertEqual(titles(state=self.kerala.pk, service="Bill Payments"), {"AllAll", "Kerala-AllSvc", "Kerala-Bill"})
        self.assertEqual(titles(state=self.kerala.pk, service="Bill Payments", q="Bill"), {"Kerala-Bill"})
        html = self.client.get(url).content.decode()
        self.assertIn("All States", html); self.assertIn("Kerala", html)

    def test_admin_pages_require_admin(self):
        self.client.force_login(self.kc)
        for name in ("add_downloadform", "downloadform_list"):
            self.assertEqual(self.client.get(_reverse("web:" + name)).status_code, 302)
        self.assertEqual(self.client.post(_reverse("web:add_downloadform"), {"title": "x"}).status_code, 302)
        self.assertEqual(_DF.objects.filter(title="x").count(), 0)

    def test_no_n_plus_one_in_admin_list(self):
        self.client.force_login(self.ho)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            self.client.get(_reverse("web:downloadform_list"))
        self.assertLess(len(ctx), 15)


# ---- Online classes: YouTube + uploaded video ----
from web.models import OnlineClass as _OC
from web.online_class_media import parse_youtube_id as _yt

_MP4 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom" + b"\x00" * 2000
_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 2000


def _vid(name="v.mp4", data=_MP4, ctype="video/mp4"):
    return _Upload(name, data, content_type=ctype)


class YouTubeParseTests(_TestCase):
    def test_accepts_standard_forms(self):
        vid = "dQw4w9WgXcQ"
        for u in (f"https://www.youtube.com/watch?v={vid}", f"https://youtu.be/{vid}?t=3",
                  f"https://m.youtube.com/watch?v={vid}&list=x", f"https://www.youtube.com/embed/{vid}",
                  f"https://www.youtube-nocookie.com/embed/{vid}", f"youtube.com/shorts/{vid}",
                  f"https://www.youtube.com/live/{vid}"):
            self.assertEqual(_yt(u), vid, u)

    def test_rejects_unsafe_or_invalid(self):
        for u in ("", "https://evil.com/watch?v=dQw4w9WgXcQ", "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
                  "javascript:alert(1)", "https://www.youtube.com/watch?v=short", "https://www.youtube.com/watch?v=dQw4w9WgXc\"onload=x",
                  "https://youtu.be/", "ftp://youtu.be/dQw4w9WgXcQ", "https://www.youtube.com/channel/UCxxxxxxxxxxxxxxxxxxxxxx"):
            self.assertIsNone(_yt(u), u)


@_override(MEDIA_ROOT=_MEDIA)
class OnlineClassTests(_TestCase):
    YT = "https://youtu.be/dQw4w9WgXcQ"

    def setUp(self):
        self.ho = _User.objects.create_user(username="hoO", password="pw12345!x", usertype="HeadOffice")
        self.centre = _User.objects.create_user(username="cO", password="pw12345!x", usertype="centre")
        self.other = _User.objects.create_user(username="eO", password="pw12345!x", usertype="Employee")
        self.add = _reverse("web:add_online_class")
        self.client.force_login(self.ho)

    def _errs(self, r):
        return {k: [str(x) for x in v] for k, v in r.context["form"].errors.items()}

    def _make_upload(self, title="Up"):
        self.client.post(self.add, {"title": title, "video_type": "upload", "video_file": _vid()})
        return _OC.objects.get(title=title)

    # 1 create YouTube
    def test_create_youtube(self):
        r = self.client.post(self.add, {"title": "Y", "description": "d", "video_type": "youtube", "youtube_url": self.YT})
        self.assertEqual(r.status_code, 302)
        c = _OC.objects.get()
        self.assertEqual((c.video_type, c.youtube_video_id, bool(c.video_file), c.has_video), ("youtube", "dQw4w9WgXcQ", False, True))

    def test_youtube_validation(self):
        r = self.client.post(self.add, {"title": "Y", "video_type": "youtube", "youtube_url": "https://evil.com/x"})
        self.assertEqual(self._errs(r)["youtube_url"], ["Enter a valid YouTube video URL (youtube.com or youtu.be)."])
        r = self.client.post(self.add, {"title": "Y", "video_type": "youtube"})
        self.assertEqual(self._errs(r)["youtube_url"], ["Enter the YouTube video URL."])
        self.assertEqual(_OC.objects.count(), 0)

    # 4 create upload
    def test_create_upload_and_unique_safe_name(self):
        c = self._make_upload()
        self.assertEqual((c.video_type, c.youtube_video_id, c.has_video), ("upload", "", True))
        self.assertRegex(c.video_file.name, r"^media/onlineclass/videos/[0-9a-f]{32}\.mp4$")  # client name not used
        c2 = self._make_upload("Up2")
        self.assertNotEqual(c.video_file.name, c2.video_file.name)

    def test_upload_webm_ok(self):
        r = self.client.post(self.add, {"title": "W", "video_type": "upload", "video_file": _vid("a.webm", _WEBM, "video/webm")})
        self.assertEqual(r.status_code, 302)

    # 5 / 6 rejections
    def test_rejects_over_50mb(self):
        big = _vid("big.mp4", _MP4 + b"\x00" * (50 * 1024 * 1024))
        r = self.client.post(self.add, {"title": "B", "video_type": "upload", "video_file": big})
        self.assertEqual(self._errs(r)["video_file"], ["Video must be 50 MB or smaller."])
        self.assertEqual(_OC.objects.count(), 0)

    def test_rejects_unsupported_and_disguised_files(self):
        for name, data in (("a.avi", _MP4), ("a.exe", b"MZ" + b"\x00" * 100), ("a.mp4", b"<?php echo 1; ?>" + b"\x00" * 50),
                           ("a.webm", _MP4), ("a.mp4", _WEBM)):
            r = self.client.post(self.add, {"title": "X", "video_type": "upload", "video_file": _vid(name, data)})
            self.assertEqual(r.status_code, 200, name)
            self.assertIn("video_file", self._errs(r), name)
        self.assertEqual(_OC.objects.count(), 0)

    def test_upload_type_requires_file_and_type_required(self):
        r = self.client.post(self.add, {"title": "X", "video_type": "upload"})
        self.assertEqual(self._errs(r)["video_file"], ["Upload a video file (MP4 or WebM, up to 50 MB)."])
        r = self.client.post(self.add, {"title": "", "description": "keep me"})
        e = self._errs(r)
        self.assertEqual(e["title"], ["Class title is required."]); self.assertEqual(e["video_type"], ["Select a video type."])
        self.assertEqual(r.context["form"]["description"].value(), "keep me")  # input preserved

    def test_inactive_source_is_ignored(self):
        r = self.client.post(self.add, {"title": "Y", "video_type": "youtube", "youtube_url": self.YT, "video_file": _vid("bad.exe", b"x")})
        self.assertEqual(r.status_code, 302)  # bad file ignored because type is YouTube
        self.assertFalse(_OC.objects.get().video_file)

    # 7 / 8 / 9 edit
    def test_edit_youtube_and_switch_type_cleans_up(self):
        import os
        c = self._make_upload()
        path = c.video_file.path
        url = _reverse("web:edit_onlineclass", args=[c.pk])
        r = self.client.post(url, {"title": "Up", "video_type": "upload"})  # no new file -> keep
        self.assertEqual(r.status_code, 302)
        c.refresh_from_db()
        self.assertEqual(c.video_file.path, path); self.assertTrue(os.path.exists(path))
        r = self.client.post(url, {"title": "Up", "video_type": "youtube", "youtube_url": self.YT})  # switch -> old file removed
        c.refresh_from_db()
        self.assertEqual((c.video_type, c.youtube_video_id, bool(c.video_file)), ("youtube", "dQw4w9WgXcQ", False))
        self.assertFalse(os.path.exists(path))
        self.assertEqual(self.client.get(url).context["form"].initial["youtube_url"], "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_replace_uploaded_video(self):
        import os
        c = self._make_upload()
        old = c.video_file.path
        self.client.post(_reverse("web:edit_onlineclass", args=[c.pk]),
                         {"title": "Up", "video_type": "upload", "video_file": _vid("n.webm", _WEBM, "video/webm")})
        c.refresh_from_db()
        self.assertTrue(c.video_file.name.endswith(".webm")); self.assertFalse(os.path.exists(old))

    def test_edit_to_upload_without_file_is_rejected(self):
        c = _OC.objects.create(title="Y", video_type="youtube", youtube_video_id="dQw4w9WgXcQ")
        r = self.client.post(_reverse("web:edit_onlineclass", args=[c.pk]), {"title": "Y", "video_type": "upload"})
        self.assertIn("video_file", self._errs(r))

    # streaming + permissions
    def test_streaming_with_range_for_eligible_users(self):
        c = self._make_upload()
        url = _reverse("web:online_class_video", args=[c.pk])
        for u in (self.centre, self.ho):
            self.client.force_login(u)
            r = self.client.get(url)
            self.assertEqual((r.status_code, r["Accept-Ranges"], r["Content-Type"]), (200, "bytes", "video/mp4"))
            self.assertEqual(len(b"".join(r.streaming_content)), len(_MP4))
        r = self.client.get(url, HTTP_RANGE="bytes=4-7")
        self.assertEqual((r.status_code, r["Content-Range"], b"".join(r.streaming_content)), (206, f"bytes 4-7/{len(_MP4)}", b"ftyp"))
        self.assertEqual(self.client.get(url, HTTP_RANGE="bytes=999999-").status_code, 416)

    def test_video_not_accessible_to_others(self):
        c = self._make_upload()
        url = _reverse("web:online_class_video", args=[c.pk])
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        # raw media URL is blocked too
        self.client.force_login(self.ho)
        self.assertEqual(self.client.get("/media/" + c.video_file.name).status_code, 404)
        # inactive classes are hidden from centres but previewable by head office
        c.is_active = False; c.save()
        self.client.force_login(self.centre)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.ho)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_management_restricted_to_head_office(self):
        c = _OC.objects.create(title="Keep", video_type="youtube", youtube_video_id="dQw4w9WgXcQ")
        self.client.force_login(self.centre)
        self.assertEqual(self.client.get(self.add).status_code, 302)
        self.assertEqual(self.client.post(self.add, {"title": "No", "video_type": "youtube", "youtube_url": self.YT}).status_code, 302)
        self.assertEqual(self.client.post(_reverse("web:edit_onlineclass", args=[c.pk]), {"title": "Hack"}).status_code, 302)
        self.assertEqual(self.client.post(_reverse("web:delete_onlineclass", args=[c.pk])).status_code, 302)
        self.assertEqual(self.client.get(_reverse("web:onlineclass_list")).status_code, 302)
        self.assertEqual(list(_OC.objects.values_list("title", flat=True)), ["Keep"])

    # 10 head office list + 11 franchise page
    def test_head_office_list_search_preview_and_delete(self):
        import os
        a = _OC.objects.create(title="Alpha tutorial", video_type="youtube", youtube_video_id="dQw4w9WgXcQ")
        b = self._make_upload("Beta upload")
        _OC.objects.create(title="Old", class_video_link="https://example.com/x")  # legacy
        url = _reverse("web:onlineclass_list")
        r = self.client.get(url)
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        for needle in ("YouTube", "Uploaded Video", "Legacy link", 'data-oc-play', 'id="ocModal"', "Preview", "Add New Class"):
            self.assertIn(needle, html)
        self.assertNotIn("youtube.com/watch", html)  # no redirecting links
        self.assertEqual({o.title for o in self.client.get(url, {"q": "alpha"}).context["onlineclass"]}, {"Alpha tutorial"})
        path = b.video_file.path
        self.client.post(_reverse("web:delete_onlineclass", args=[b.pk]))
        self.assertFalse(_OC.objects.filter(pk=b.pk).exists()); self.assertFalse(os.path.exists(path))

    def test_franchise_page_plays_in_modal_only(self):
        a = _OC.objects.create(title="Alpha", description="About", video_type="youtube", youtube_video_id="dQw4w9WgXcQ")
        b = self._make_upload("Beta")
        _OC.objects.create(title="Hidden", video_type="youtube", youtube_video_id="aaaaaaaaaaa", is_active=False)
        _OC.objects.create(title="Legacy", class_video_link="https://example.com/x")
        self.client.force_login(self.centre)
        r = self.client.get(_reverse("web:online_class"))
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertEqual({c.title for c in r.context["onlineclass"]}, {"Alpha", "Beta", "Legacy"})
        self.assertIn("Total Classes: 3", html)
        self.assertIn('data-yt="dQw4w9WgXcQ"', html)
        self.assertIn(_reverse("web:online_class_video", args=[b.pk]), html)
        self.assertIn("Watch Video", html); self.assertIn("Video not available", html)
        self.assertIn('id="ocModal"', html)
        self.assertNotIn("youtube.com/watch", html); self.assertNotIn("youtu.be", html)
        self.assertNotIn("target=\"_blank\"", html.split('class="oc-grid"')[1].split("</main>")[0] if '</main>' in html else html.split('class="oc-grid"')[1][:6000])
        self.assertNotIn(b.video_file.name, html)  # storage path never exposed
        self.assertNotIn("glightbox", html)

    def test_franchise_page_requires_centre(self):
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(_reverse("web:online_class")).status_code, 302)
        self.client.logout()
        self.assertEqual(self.client.get(_reverse("web:online_class")).status_code, 302)

    def test_dashboard_widget_links_into_modal(self):
        src = open("templates/web/franchise/centre_dashboard.html", encoding="utf-8").read()
        self.assertIn("{% url 'web:online_class' %}?watch={{ class.pk }}", src)
        self.assertNotIn('href="{{ class.class_video_link }}"', src)  # no external redirect

    # 13 existing records + migration backfill
    def test_legacy_records_still_work_and_backfill(self):
        import importlib
        mig = importlib.import_module("web.migrations.0016_onlineclass_backfill_youtube")
        from django.apps import apps
        old = _OC.objects.create(title="L1", class_video_link="https://www.youtube.com/embed/dQw4w9WgXcQ")
        odd = _OC.objects.create(title="L2", class_video_link="https://vimeo.com/123")
        none = _OC.objects.create(title="L3")
        mig.backfill(apps, None)
        for o in (old, odd, none):
            o.refresh_from_db()
        self.assertEqual((old.video_type, old.youtube_video_id), ("youtube", "dQw4w9WgXcQ"))
        self.assertEqual(old.class_video_link, "https://www.youtube.com/embed/dQw4w9WgXcQ")  # untouched
        self.assertEqual((odd.video_type, odd.is_legacy, odd.has_video), ("", True, False))  # kept, not iframed
        self.assertEqual(none.has_video, False)
        self.client.force_login(self.centre)
        self.assertEqual(self.client.get(_reverse("web:online_class")).status_code, 200)

    def test_storage_hook_is_modular(self):
        from django.core.files.storage import default_storage, FileSystemStorage
        from django.test import override_settings
        from web.online_class_media import online_class_video_storage
        self.assertIs(online_class_video_storage(), default_storage)
        with override_settings(ONLINE_CLASS_VIDEO_STORAGE="django.core.files.storage.FileSystemStorage"):
            self.assertIsInstance(online_class_video_storage(), FileSystemStorage)


# ---- Franchise dashboard: Latest News ----
from web.models import LatestNewsCentre as _News


def _big_png(name="n.png", size=(1600, 900)):
    buf = _io.BytesIO()
    _Image.new("RGB", size, "blue").save(buf, "PNG")
    return _Upload(name, buf.getvalue(), content_type="image/png")


@_override(MEDIA_ROOT=_MEDIA)
class FranchiseLatestNewsTests(_TestCase):
    def setUp(self):
        self.centre = _User.objects.create_user(username="cN", password="pw12345!x", usertype="centre")
        _Centre.objects.create(user=self.centre, owner_centre="o", mobile="9000000009", aadhaar_number="123456789012",
                               email="n@e.com", centre_phone_number="9000000009", state="kerala", location="x")
        self.ho = _User.objects.create_user(username="hN", password="pw12345!x", usertype="HeadOffice")

    def _news(self, n, image=True):
        return [_News.objects.create(title=f"News {i}", content=f"Content {i}", image=_big_png(f"n{i}.png") if image else "")
                for i in range(1, n + 1)]

    def test_dashboard_shows_latest_five_newest_first(self):
        self._news(7)
        html = self._dash_html()
        section = html.split('id="cdxNewsTitle"')[1].split("</section>")[0]
        for i in (7, 6, 5, 4, 3):
            self.assertIn(f"News {i}", section)
        self.assertNotIn("News 2", section); self.assertNotIn("News 1", section)
        self.assertLess(section.index("News 7"), section.index("News 3"))  # newest first
        self.assertEqual(section.count("data-news-open"), 5)
        self.assertIn(_reverse("web:franchise_latest_news"), section)  # View All
        self.assertIn("View Details", section)
        # thumbnails, not the full upload, are used for the card image
        self.assertIn("/thumb/", section); self.assertIn('loading="lazy"', section)
        # the remaining sections are untouched
        for needle in ("Online Classes", "Wallet Summary"):
            self.assertIn(needle, html)

    def _dash_html(self):
        self.client.force_login(self.centre)
        r = self.client.get(_reverse("web:centre_dashboard"))
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def test_dashboard_without_news(self):
        html = self._dash_html()
        self.assertIn("No latest news available.", html)
        self.assertIn("Latest News", html)
        self.assertNotIn("No updates yet.", html)

    def test_news_without_image_falls_back_to_icon(self):
        _News.objects.create(title="Plain", content="c", image="")
        section = self._dash_html().split('id="cdxNewsTitle"')[1].split("</section>")[0]
        self.assertIn("Plain", section); self.assertIn("cdx-news-ph", section)

    def test_view_all_lists_everything_with_search_hooks(self):
        self._news(7)
        self.client.force_login(self.centre)
        r = self.client.get(_reverse("web:franchise_latest_news"))
        html = r.content.decode()
        self.assertEqual(r.status_code, 200)
        self.assertIn("Total News: 7", html)
        self.assertEqual(html.count('data-search="News '), 7)
        self.assertIn('id="searchInput"', html); self.assertIn('id="nwModal"', html)
        self.assertIn('data-content="Content 7"', html)

    def test_view_all_empty_state(self):
        self.client.force_login(self.centre)
        self.assertIn("No latest news available.", self.client.get(_reverse("web:franchise_latest_news")).content.decode())

    def test_thumbnail_is_small_jpeg(self):
        n = self._news(1)[0]
        self.client.force_login(self.centre)
        r = self.client.get(_reverse("web:franchise_latest_news_thumb", args=[n.pk]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/jpeg"))
        data = b"".join(r.streaming_content)
        img = _Image.open(_io.BytesIO(data))
        self.assertLessEqual(img.width, 480)
        self.assertLess(len(data), n.image.size)
        self.assertEqual(self.client.get(_reverse("web:franchise_latest_news_thumb", args=[99999])).status_code, 404)

    def test_missing_image_file_gives_404_not_500(self):
        import os
        n = self._news(1)[0]
        os.remove(n.image.path)
        self.client.force_login(self.centre)
        self.assertEqual(self.client.get(_reverse("web:franchise_latest_news_thumb", args=[n.pk])).status_code, 404)
        self.assertEqual(self.client.get(_reverse("web:franchise_latest_news")).status_code, 200)  # page still renders

    def test_access_control(self):
        n = self._news(1)[0]
        urls = [_reverse("web:franchise_latest_news"), _reverse("web:franchise_latest_news_thumb", args=[n.pk])]
        for u in urls:
            self.client.logout()
            self.assertEqual(self.client.get(u).status_code, 302)       # anonymous -> login
            self.client.force_login(self.ho)
            self.assertEqual(self.client.get(u).status_code, 302)       # head office is not a franchise user
            self.client.force_login(self.centre)
            self.assertEqual(self.client.get(u).status_code, 200)

    def test_head_office_publishing_appears_and_admin_unchanged(self):
        self.client.force_login(self.ho)
        self.assertEqual(self.client.get(_reverse("web:latest_news_list")).status_code, 200)
        r = self.client.post(_reverse("web:latest_news_add"), {"title": "Fresh", "content": "Just published", "image": _big_png("f.png")})
        self.assertEqual(r.status_code, 302)
        self.assertIn("Fresh", self._dash_html().split('id="cdxNewsTitle"')[1].split("</section>")[0])
        self.assertIn("Fresh", self.client.get(_reverse("web:franchise_latest_news")).content.decode())

    def test_dashboard_has_one_news_section_and_no_latest_updates(self):
        self._news(3)
        html = self._dash_html()
        self.assertNotIn("Latest Updates", html)
        self.assertEqual(html.count('id="cdxNewsTitle"'), 1)
        self.assertEqual(html.count("<h2 id=\"cdxNewsTitle\">Latest News</h2>"), 1)
        self.assertEqual(html.count("<h2>Online Classes</h2>"), 1)
        self.assertEqual(html.count("<h2>Wallet Summary</h2>"), 1)
        # news card (above) comes before the Online Classes / Wallet row
        self.assertLess(html.index('id="cdxNewsTitle"'), html.index("<h2>Online Classes</h2>"))
        self.assertLess(html.index("<h2>Online Classes</h2>"), html.index("<h2>Wallet Summary</h2>"))
        self.assertEqual(html.count('class="cdx-news-item" data-news-open'), 3)  # one set of cards, no duplicates

    def test_sidebar_has_latest_news_item_for_centres_only(self):
        url = _reverse("web:franchise_latest_news")
        html = self._dash_html()
        nav = html[html.index('id="navbar-nav"'):html.index('class="cdx-main')]  # sidebar only
        self.assertEqual(nav.count(f'href="{url}"'), 1)
        self.assertEqual(nav.count('data-lucide="newspaper"'), 1)
        labels = [l for l in __import__("re").findall(r'data-key="t-dashboards">([^<]+)<', nav)]
        self.assertLess(labels.index("Service"), labels.index("Latest News"))
        self.assertLess(labels.index("Latest News"), labels.index("Wallet"))
        # head office sidebar does not get the franchise item
        self.client.force_login(self.ho)
        ho_html = self.client.get(_reverse("web:latest_news_list")).content.decode()
        self.assertNotIn(f'href="{url}"', ho_html)

    def test_active_highlight_matches_news_page(self):
        self.client.force_login(self.centre)
        html = self.client.get(_reverse("web:franchise_latest_news")).content.decode()
        self.assertIn("_sidebar_active" if False else "ssc-active", html)  # script that marks the longest matching href
        self.assertIn(f'href="{_reverse("web:franchise_latest_news")}"', html)


# ---- Centre-based default Service navigation ----
@_override(MEDIA_ROOT=_MEDIA)
class MyStateServicesNavigationTests(_TestCase):
    def setUp(self):
        self.kerala = _AddState.objects.create(state_name="Kerala", logo=_png("k.png"))
        self.tn = _AddState.objects.create(state_name="Tamil Nadu", logo=_png("t.png"))
        _StateService.objects.create(state=self.kerala, service_name="K-Active", service_logo="x.png", service_link="https://k.example")
        _StateService.objects.create(state=self.kerala, service_name="K-Inactive", service_logo="x.png", is_active=False)
        _StateService.objects.create(state=self.tn, service_name="TN-Service", service_logo="x.png", service_link="https://t.example")
        self.kc = self._centre("kc", "kerala", "9100000001")
        self.tc = self._centre("tc", "tamilnadu", "9100000002")
        self.nc = self._centre("nc", "goa", "9100000003")     # state has no AddState row
        self.ec = self._centre("ec", "", "9100000004")        # no registered state
        self.mine = _reverse("web:my_state_services")
        self.kerala_url = _reverse("web:state_detail", kwargs={"slug": self.kerala.slug})
        self.tn_url = _reverse("web:state_detail", kwargs={"slug": self.tn.slug})
        self.all_url = _reverse("web:state_list")

    def _centre(self, username, state, mobile):
        u = _User.objects.create_user(username=username, password="pw12345!x", usertype="centre")
        _Centre.objects.create(user=u, owner_centre=username, mobile=mobile, aadhaar_number="123456789012",
                               email=f"{username}@e.com", centre_phone_number=mobile, state=state, location="x")
        return u

    # Case 1 / 2: each centre lands on its own state, found through its profile
    def test_entry_point_opens_the_centres_own_state(self):
        for user, target in ((self.kc, self.kerala_url), (self.tc, self.tn_url)):
            self.client.force_login(user)
            r = self.client.get(self.mine)
            self.assertRedirects(r, target, fetch_redirect_response=False)
            self.assertEqual(r.status_code, 302)  # temporary, so Back/Forward are not cached away
            self.assertEqual(self.client.get(target).status_code, 200)

    def test_all_service_entry_points_use_the_same_url(self):
        for user in (self.kc, self.tc):
            self.client.force_login(user)
            html = self.client.get(_reverse("web:centre_dashboard")).content.decode()
            nav = html[html.index('id="navbar-nav"'):html.index('class="cdx-main')]
            main = html[html.index('class="cdx-main'):]
            self.assertEqual(nav.count(f'href="{self.mine}"'), 1)          # sidebar Service
            self.assertEqual(main.count(f'href="{self.mine}"'), 3)         # View All, All Services, Browse by state
            self.assertNotIn(f'href="{self.all_url}"', html)                # no direct All States entry left
            for other in ("Wallet", "Download Forms", "Online Class"):      # other Quick Actions kept
                self.assertIn(f"<span>{other}</span>", main)

    # Case 3: Kerala -> All States -> Tamil Nadu -> My State Services -> Kerala
    def test_all_states_flow_and_my_state_button(self):
        self.client.force_login(self.kc)
        kerala_html = self.client.get(self.kerala_url).content.decode()
        self.assertIn(f'href="{self.all_url}"', kerala_html); self.assertIn("All States", kerala_html)
        self.assertNotIn("My State Services", kerala_html)               # already on own state
        all_html = self.client.get(self.all_url).content.decode()
        self.assertEqual(self.client.get(self.all_url).status_code, 200)
        for name in ("Kerala", "Tamil Nadu"):
            self.assertIn(f'data-name="{name}"', all_html)               # every state is listed
        self.assertIn(f'href="{self.tn_url}"', all_html)
        self.assertIn("My State Services", all_html)
        tn_html = self.client.get(self.tn_url).content.decode()
        self.assertIn("TN-Service", tn_html); self.assertNotIn("K-Active", tn_html)  # only that state's services
        self.assertIn(f'href="{self.mine}"', tn_html); self.assertIn("My State Services", tn_html)
        self.assertRedirects(self.client.get(self.mine), self.kerala_url, fetch_redirect_response=False)

    # Case 4: missing / unresolvable state -> All States, no crash, no bad URL
    def test_missing_or_unresolvable_state_falls_back_to_all_states(self):
        for user in (self.nc, self.ec):
            self.client.force_login(user)
            r = self.client.get(self.mine)
            self.assertRedirects(r, self.all_url, fetch_redirect_response=False)
            page = self.client.get(self.all_url)
            self.assertEqual(page.status_code, 200)
            self.assertIn("could not be found", "".join(str(m) for m in page.context["messages"]))
            self.assertNotIn("My State Services", page.content.decode())  # nothing to return to

    def test_centre_without_profile_does_not_crash(self):
        u = _User.objects.create_user(username="orphan", password="pw12345!x", usertype="centre")
        self.client.force_login(u)
        self.assertRedirects(self.client.get(self.mine), self.all_url, fetch_redirect_response=False)

    # Case 5: direct URLs, refresh, no redirect loop
    def test_direct_urls_refresh_and_no_loop(self):
        self.client.force_login(self.kc)
        for _ in range(2):  # refresh
            self.assertEqual(self.client.get(self.tn_url).status_code, 200)
            self.assertEqual(self.client.get(self.kerala_url).status_code, 200)
        r = self.client.get(self.mine, follow=True)
        self.assertEqual(r.redirect_chain, [(self.kerala_url, 302)])
        self.assertEqual(self.client.get(_reverse("web:state_detail", kwargs={"slug": "nowhere"})).status_code, 404)

    # permissions: entry point only for signed-in centres; existing pages stay open as before
    def test_permissions_unchanged(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.mine).status_code, 302)
        ho = _User.objects.create_user(username="hoNav", password="pw12345!x", usertype="HeadOffice")
        self.client.force_login(ho)
        self.assertEqual(self.client.get(self.mine).status_code, 302)
        for u in (self.kerala_url, self.tn_url, self.all_url):  # pages were public and remain so
            self.client.logout()
            r = self.client.get(u)
            self.assertEqual(r.status_code, 200)
            self.assertNotIn("My State Services", r.content.decode())
        # another centre's state is never read from request input
        self.client.force_login(self.kc)
        self.assertRedirects(self.client.get(self.mine, {"state": "tamil-nadu", "centre": self.tc.pk}), self.kerala_url, fetch_redirect_response=False)

    # Case 6: existing behaviour untouched
    def test_existing_listings_search_and_counts_unchanged(self):
        self.client.force_login(self.kc)
        r = self.client.get(self.kerala_url)
        html = r.content.decode()
        self.assertIn("K-Active", html); self.assertIn("K-Inactive", html)   # inactive still listed, as before
        self.assertIn("Total Services: 2", html)
        self.assertIn('id="searchInput"', html); self.assertEqual(html.count('data-name="K-'), 2)
        self.assertIn('href="https://k.example"', html)                      # card still opens the service link
        states = {s.pk: s.service_count for s in self.client.get(self.all_url).context["states"]}
        self.assertEqual(states[self.kerala.pk], 2); self.assertEqual(states[self.tn.pk], 1)  # counts include inactive
        self.assertIn('id="searchInput"', self.client.get(self.all_url).content.decode())

    def test_sidebar_active_state_follows_service_menu(self):
        self.client.force_login(self.kc)
        for url in (self.kerala_url, self.tn_url, self.all_url):
            html = self.client.get(url).content.decode()
            self.assertIn(f'["/franchise-dashboard/services/", "{self.mine}"]', html)
            self.assertIn(f'["/franchise-dashboard/all-states/", "{self.mine}"]', html)
            nav = html[html.index('id="navbar-nav"'):]
            self.assertIn(f'href="{self.mine}"', nav)  # the link the script highlights exists in the sidebar

    def test_head_office_sidebar_untouched(self):
        ho = _User.objects.create_user(username="hoNav2", password="pw12345!x", usertype="HeadOffice")
        self.client.force_login(ho)
        html = self.client.get(_reverse("web:latest_news_list")).content.decode()
        self.assertIn(_reverse("web:admin_state_list"), html)
        self.assertNotIn(self.mine, html)
