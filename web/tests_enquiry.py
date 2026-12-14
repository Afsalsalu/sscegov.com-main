from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings
from django.urls import reverse

from . import enquiry_service as svc
from .models import (
    CentreUserAccount,
    EnquiryMessage,
    EnquirySettings,
    EnquiryStatusHistory,
    EnquiryTicket,
)

User = get_user_model()
LOCMEM = "django.core.mail.backends.locmem.EmailBackend"
ML = "ഹലോ, എനിക്ക് സഹായം വേണം"
TA = "வணக்கம், எனக்கு உதவி தேவை"


def make_centre(username, mobile, email="", centre_email="", user_email=""):
    user = User.objects.create_user(username=username, password="x", usertype="centre", email=user_email)
    centre = CentreUserAccount.objects.create(
        user=user, username=username, owner_centre=f"Owner {username}", mobile=mobile,
        aadhaar_number=mobile * 100, centre_phone_number=mobile, state="kerala",
        centre_name=f"Centre {username}", email=email, centre_email=centre_email,
    )
    return user, centre


@override_settings(EMAIL_BACKEND=LOCMEM, DEFAULT_FROM_EMAIL="noreply@example.com",
                   ENQUIRY_EMAIL_NOTIFICATIONS_ENABLED=True)
class EnquiryBase(TestCase):
    def setUp(self):
        self.user, self.centre = make_centre("c1", 9100000001, email="c1@example.com")
        self.user2, self.centre2 = make_centre("c2", 9100000002, email="c2@example.com")
        self.admin = User.objects.create_user(username="ho", password="x", usertype="HeadOffice")
        self.super = User.objects.create_user(username="adm", password="x", usertype="Administrator")
        s = EnquirySettings.load()
        s.admin_notification_email = "admin@example.com"
        s.save()

    def login(self, user):
        self.client.force_login(user)

    def new_ticket(self, user=None, centre=None, subject="Help", body="Please help"):
        return svc.create_ticket(centre or self.centre, user or self.user, subject, "general", body)


class EmailResolutionTests(EnquiryBase):
    def test_priority(self):
        _, c = make_centre("p1", 9100000011, email="a@x.com", centre_email="b@x.com", user_email="c@x.com")
        self.assertEqual(svc.centre_email(c), "a@x.com")
        c.email = ""
        self.assertEqual(svc.centre_email(c), "b@x.com")
        c.centre_email = "  "
        self.assertEqual(svc.centre_email(c), "c@x.com")
        c.user.email = ""
        self.assertEqual(svc.centre_email(c), "")


class AccessTests(EnquiryBase):
    def test_anonymous_redirected(self):
        for name in ("web:enquiry_new", "web:enquiry_my_tickets", "web:enquiry_admin_list", "web:enquiry_settings"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)

    def test_non_centre_users_blocked_from_centre_pages(self):
        for usertype in ("subcentre", "State", "HeadOffice"):
            u = User.objects.create_user(username=f"u_{usertype}", password="x", usertype=usertype)
            self.login(u)
            for name in ("web:enquiry_new", "web:enquiry_my_tickets"):
                r = self.client.get(reverse(name))
                self.assertEqual(r.status_code, 302, (usertype, name))
                self.assertNotIn("/franchise-dashboard/enquiries", r["Location"])

    def test_centre_blocked_from_admin_pages(self):
        self.login(self.user)
        t, _ = self.new_ticket()
        for url in (reverse("web:enquiry_admin_list"), reverse("web:enquiry_settings"),
                    reverse("web:enquiry_admin_detail", args=[t.pk])):
            self.assertEqual(self.client.get(url).status_code, 302)
        r = self.client.post(reverse("web:enquiry_settings"), {"admin_notification_email": "x@y.com"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(EnquirySettings.load().admin_notification_email, "admin@example.com")

    def test_centre_cannot_see_other_centres_ticket(self):
        t, _ = self.new_ticket(self.user2, self.centre2)
        self.login(self.user)
        self.assertEqual(self.client.get(reverse("web:enquiry_thread", args=[t.pk])).status_code, 404)
        r = self.client.post(reverse("web:enquiry_thread", args=[t.pk]), {"body": "hack"})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(t.messages.count(), 1)
        listing = self.client.get(reverse("web:enquiry_my_tickets"))
        self.assertNotContains(listing, t.ticket_no)

    def test_admin_post_actions_require_post_and_csrf_free_get_does_nothing(self):
        t, m = self.new_ticket()
        m.email_status = "failed"
        m.save()
        self.login(self.admin)
        r = self.client.get(reverse("web:enquiry_retry_email", args=[t.pk, m.pk]))
        self.assertEqual(r.status_code, 405)


class TicketFlowTests(EnquiryBase):
    def test_floating_button_only_for_centre(self):
        self.login(self.user)
        r = self.client.get(reverse("web:enquiry_new"))
        self.assertContains(r, 'class="eq-fab"')

    def test_create_via_view_and_email_to_admin(self):
        self.login(self.user)
        r = self.client.post(reverse("web:enquiry_new"), {"subject": "Wallet", "category": "payment", "message": "Money missing"})
        t = EnquiryTicket.objects.get()
        self.assertRedirects(r, reverse("web:enquiry_thread", args=[t.pk]))
        self.assertEqual(t.ticket_no, f"ENQ-{t.pk:06d}")
        self.assertEqual(t.status, "new")
        self.assertEqual(t.centre, self.centre)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["admin@example.com"])
        self.assertIn("Money missing", mail.outbox[0].body)
        self.assertEqual(t.messages.get().email_status, "sent")
        self.assertEqual(EnquiryStatusHistory.objects.filter(ticket=t).count(), 1)

    def test_validation_errors_keep_input(self):
        self.login(self.user)
        r = self.client.post(reverse("web:enquiry_new"), {"subject": "   ", "category": "general", "message": "x" * 6000})
        self.assertEqual(EnquiryTicket.objects.count(), 0)
        self.assertContains(r, "This field is required.")
        self.assertContains(r, "inv")

    def test_conversation_and_status_transitions(self):
        t, _ = self.new_ticket()
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "reply", "body": "We checked"})
        t.refresh_from_db()
        self.assertEqual(t.status, "waiting_centre")
        self.assertEqual(mail.outbox[-1].to, ["c1@example.com"])
        self.login(self.user)
        self.client.post(reverse("web:enquiry_thread", args=[t.pk]), {"body": "Thanks, one more thing"})
        t.refresh_from_db()
        self.assertEqual(t.status, "open")
        self.assertEqual(t.messages.count(), 3)
        self.assertEqual(mail.outbox[-1].to, ["admin@example.com"])
        r = self.client.get(reverse("web:enquiry_thread", args=[t.pk]))
        for text in ("Please help", "We checked", "Thanks, one more thing"):
            self.assertContains(r, text)

    def test_admin_status_change_history_and_closed_blocks_replies(self):
        t, _ = self.new_ticket()
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "status", "status": "closed", "note": "done"})
        t.refresh_from_db()
        self.assertEqual(t.status, "closed")
        self.assertIsNotNone(t.closed_at)
        self.assertTrue(EnquiryStatusHistory.objects.filter(ticket=t, new_status="closed", note="done").exists())
        self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "reply", "body": "late"})
        self.assertEqual(t.messages.count(), 1)
        self.login(self.user)
        self.client.post(reverse("web:enquiry_thread", args=[t.pk]), {"body": "late"})
        self.assertEqual(t.messages.count(), 1)
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "status", "status": "bogus"})
        t.refresh_from_db()
        self.assertEqual(t.status, "closed")

    def test_administrator_usertype_allowed_and_list_search(self):
        t, _ = self.new_ticket(subject="Printer broken")
        self.login(self.super)
        r = self.client.get(reverse("web:enquiry_admin_list"), {"q": "Printer"})
        self.assertContains(r, t.ticket_no)
        r = self.client.get(reverse("web:enquiry_admin_list"), {"q": "zzz"})
        self.assertNotContains(r, t.ticket_no)

    def test_sidebar_links(self):
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("web:enquiry_admin_list")), reverse("web:enquiry_admin_list"))
        self.login(self.user)
        self.assertContains(self.client.get(reverse("web:enquiry_new")), reverse("web:enquiry_my_tickets"))


class UnicodeTests(EnquiryBase):
    def test_roundtrip_exact(self):
        subject = "സഹായം / உதவி / Help"
        body = f"{ML}\n{TA}\n  English line with  spaces  \n"
        self.login(self.user)
        self.client.post(reverse("web:enquiry_new"), {"subject": subject, "category": "general", "message": body})
        t = EnquiryTicket.objects.get()
        t.refresh_from_db()
        self.assertEqual(t.subject, subject)
        self.assertEqual(t.messages.get().body, body)
        sent = mail.outbox[0]
        self.assertIn(subject, sent.subject)
        self.assertIn(body, sent.body)
        page = self.client.get(reverse("web:enquiry_thread", args=[t.pk])).content.decode("utf-8")
        self.assertIn(ML, page)
        self.assertIn(TA, page)


class EmailDeliveryTests(EnquiryBase):
    def test_failure_keeps_message_and_retry_does_not_duplicate(self):
        with mock.patch("web.enquiry_service.EmailMessage.send", side_effect=OSError("smtp down")):
            t, m = self.new_ticket()
        m.refresh_from_db()
        self.assertEqual(EnquiryTicket.objects.count(), 1)
        self.assertEqual(m.email_status, "failed")
        self.assertIn("smtp down", m.email_error)
        self.assertEqual(m.email_attempts, 1)
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("web:enquiry_admin_detail", args=[t.pk])), "Retry email")
        self.client.post(reverse("web:enquiry_retry_email", args=[t.pk, m.pk]))
        m.refresh_from_db()
        self.assertEqual(m.email_status, "sent")
        self.assertEqual(m.email_attempts, 2)
        self.assertEqual(t.messages.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        # a sent message cannot be re-sent
        self.client.post(reverse("web:enquiry_retry_email", args=[t.pk, m.pk]))
        self.assertEqual(len(mail.outbox), 1)

    def test_admin_email_not_configured_is_skipped_and_flagged(self):
        s = EnquirySettings.load()
        s.admin_notification_email = ""
        s.save()
        t, m = self.new_ticket()
        self.assertEqual(m.email_status, "skipped")
        self.assertEqual(len(mail.outbox), 0)
        self.login(self.admin)
        self.assertContains(self.client.get(reverse("web:enquiry_admin_list")), "not configured")
        s.admin_notification_email = "later@example.com"
        s.save()
        self.client.post(reverse("web:enquiry_retry_email", args=[t.pk, m.pk]))
        m.refresh_from_db()
        self.assertEqual(m.email_status, "sent")
        self.assertEqual(mail.outbox[0].to, ["later@example.com"])

    def test_centre_without_any_email_still_saves_ticket_and_reply(self):
        user, centre = make_centre("noemail", 9100000033)
        t, m = svc.create_ticket(centre, user, "S", "general", "B")
        self.assertEqual(m.email_status, "sent")  # to admin
        self.login(self.admin)
        r = self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "reply", "body": "ok"}, follow=True)
        reply = t.messages.filter(sender_type="admin").get()
        self.assertEqual(reply.email_status, "skipped")
        self.assertContains(r, "no registered email")

    def test_settings_page_saves_and_validates(self):
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_settings"), {"admin_notification_email": "new@example.com"})
        self.assertEqual(EnquirySettings.load().admin_notification_email, "new@example.com")
        r = self.client.post(reverse("web:enquiry_settings"), {"admin_notification_email": "not-an-email"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(EnquirySettings.load().admin_notification_email, "new@example.com")


@override_settings(ENQUIRY_EMAIL_NOTIFICATIONS_ENABLED=False)
class EmailDisabledTests(EnquiryBase):
    def test_default_setting_is_off(self):
        from django.conf import settings as real
        with override_settings():
            del real.ENQUIRY_EMAIL_NOTIFICATIONS_ENABLED
            self.assertFalse(svc.email_enabled())

    def test_conversation_works_without_email(self):
        self.login(self.user)
        self.client.post(reverse("web:enquiry_new"), {"subject": "Hi", "category": "general", "message": "First"})
        t = EnquiryTicket.objects.get()
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_admin_detail", args=[t.pk]), {"action": "reply", "body": "Answer"})
        self.login(self.user)
        self.client.post(reverse("web:enquiry_thread", args=[t.pk]), {"body": "Again"})
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(list(t.messages.values_list("body", flat=True)), ["First", "Answer", "Again"])
        self.assertTrue(all(m.email_status == "pending" and m.email_attempts == 0 for m in t.messages.all()))
        page = self.client.get(reverse("web:enquiry_thread", args=[t.pk])).content.decode()
        for text in ("First", "Answer", "Again"):
            self.assertIn(text, page)

    def test_admin_ui_hides_email_details(self):
        t, m = self.new_ticket()
        m.email_status, m.email_error = "failed", "boom-secret"
        m.save()
        s = EnquirySettings.load()
        s.admin_notification_email = ""
        s.save()
        self.login(self.admin)
        detail = self.client.get(reverse("web:enquiry_admin_detail", args=[t.pk]))
        for hidden in ("Retry email", "boom-secret", "Email to admin", "not configured", "no registered email"):
            self.assertNotContains(detail, hidden)
        lst = self.client.get(reverse("web:enquiry_admin_list"))
        for hidden in ("Needs attention", "not configured"):
            self.assertNotContains(lst, hidden)
        self.assertContains(lst, t.ticket_no)

    def test_retry_blocked_and_records_preserved(self):
        t, m = self.new_ticket()
        m.email_status = "failed"
        m.save()
        self.login(self.admin)
        self.client.post(reverse("web:enquiry_retry_email", args=[t.pk, m.pk]))
        m.refresh_from_db()
        self.assertEqual(m.email_status, "failed")
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual(t.messages.count(), 1)
