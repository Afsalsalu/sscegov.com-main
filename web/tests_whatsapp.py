import json
import re
import shutil
import subprocess
from pathlib import Path
from unittest import mock, skipUnless

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import Client, TestCase
from django.urls import reverse

from . import whatsapp_service as svc
from .models import (
    AddState,
    CentreUserAccount,
    WhatsAppContact,
    WhatsAppStateAssignment,
)

User = get_user_model()
ROOT = Path(__file__).resolve().parent.parent


def make_state(name):
    return AddState.objects.create(state_name=name, logo="x.png")


def make_centre(username, mobile, state="kerala", usertype="centre"):
    user = User.objects.create_user(username=username, password="pw-12345", usertype=usertype)
    centre = CentreUserAccount.objects.create(
        user=user, username=username, owner_centre=f"O {username}", mobile=mobile,
        aadhaar_number=mobile * 100, centre_phone_number=mobile, state=state, centre_name=f"C {username}")
    return user, centre


class Base(TestCase):
    def setUp(self):
        self.kerala = make_state("Kerala")
        self.tn = make_state("Tamil Nadu")
        self.goa = make_state("Goa")
        self.user, self.centre = make_centre("k1", 9300000001, "kerala")
        self.tn_user, _ = make_centre("t1", 9300000002, "tamilnadu")
        self.ho = User.objects.create_user(username="ho", password="x", usertype="HeadOffice")
        self.adm = User.objects.create_user(username="adm", password="x", usertype="Administrator")

    def contact(self, label, number="9876543210", active=True, states=()):
        return svc.save_contact(None, label, svc.normalize_number(number), active, states)

    def resolve(self, user):
        c = Client()
        c.force_login(user)
        return c.get(reverse("web:whatsapp_resolve"))


class NumberTests(TestCase):
    def test_formats(self):
        for raw in ("9876543210", "+91 9876543210", "91-9876543210", "(91) 9876543210", " +91 98765-43210 ", "0091 9876543210"):
            self.assertEqual(svc.normalize_number(raw), "919876543210", raw)

    def test_international_and_invalid(self):
        self.assertEqual(svc.normalize_number("+44 20 7946 0958"), "442079460958")
        self.assertEqual(svc.normalize_number("+1 (415) 555-2671"), "14155552671")
        for bad in ("", "abc", "12345", "98765 4321a", "0123456789", "+0 1234567890", "1" * 16, "5-5-5"):
            with self.assertRaises(ValidationError, msg=bad):
                svc.normalize_number(bad)

    def test_stored_normalised_via_form(self):
        c = Client()
        c.force_login(User.objects.create_user(username="h", password="x", usertype="HeadOffice"))
        c.post(reverse("web:whatsapp_add"), {"label": "A", "whatsapp_number": "+91 98765-43210", "is_active": "on"})
        self.assertEqual(WhatsAppContact.objects.get().whatsapp_number, "919876543210")
        r = c.post(reverse("web:whatsapp_add"), {"label": "B", "whatsapp_number": "nope"})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "valid WhatsApp number")
        self.assertEqual(WhatsAppContact.objects.count(), 1)


class AssignmentTests(Base):
    def test_multiple_states_and_draft(self):
        c = self.contact("A", states=[self.kerala, self.tn])
        self.assertEqual(c.assignments.count(), 2)
        d = self.contact("Draft")
        self.assertEqual(svc.contact_status(WhatsAppContact.objects.get(pk=d.pk)), "Draft")
        self.assertEqual(svc.contact_status(WhatsAppContact.objects.get(pk=c.pk)), "Active")

    def test_two_active_contacts_cannot_share_state(self):
        a = self.contact("Support A", states=[self.kerala])
        with self.assertRaises(svc.AssignmentConflict) as cm:
            self.contact("B", states=[self.kerala, self.goa])
        self.assertIn('Kerala is already assigned to "Support A".', str(cm.exception))
        self.assertEqual(WhatsAppContact.objects.count(), 1)  # nothing partially saved
        self.assertEqual(a.assignments.get().active_state, self.kerala)

    def test_inactive_contact_releases_and_reactivation_checks(self):
        a = self.contact("A", states=[self.kerala])
        svc.set_contact_active(a, False)
        self.assertIsNone(a.assignments.get().active_state)
        b = self.contact("B", states=[self.kerala])  # allowed now
        with self.assertRaises(svc.AssignmentConflict) as cm:
            svc.set_contact_active(a, True)
        self.assertIn('"B"', str(cm.exception))
        a.refresh_from_db()
        self.assertFalse(a.is_active)
        svc.set_contact_active(b, False)
        svc.set_contact_active(a, True)
        self.assertEqual(a.assignments.get().active_state, self.kerala)

    def test_inactive_contact_may_hold_conflicting_state_without_reserving(self):
        self.contact("A", states=[self.kerala])
        i = self.contact("Idle", active=False, states=[self.kerala])
        self.assertIsNone(i.assignments.get().active_state)

    def test_editing_assignments_keeps_active_state_consistent(self):
        a = self.contact("A", states=[self.kerala, self.tn])
        svc.save_contact(a, "A2", "919876543210", True, [self.tn, self.goa])
        rows = {x.state_id: x.active_state_id for x in a.assignments.all()}
        self.assertEqual(rows, {self.tn.pk: self.tn.pk, self.goa.pk: self.goa.pk})
        svc.save_contact(a, "A2", "919876543210", False, [self.tn, self.goa])
        self.assertTrue(all(x.active_state_id is None for x in a.assignments.all()))
        self.assertEqual(WhatsAppContact.objects.get().label, "A2")

    def test_draft_can_be_saved_and_is_not_resolved(self):
        self.contact("Draft", states=[])
        self.assertEqual(WhatsAppStateAssignment.objects.count(), 0)
        self.assertEqual(self.resolve(self.user).json()["available"], False)

    def test_concurrent_conflict_hits_database_constraint(self):
        self.contact("A", states=[self.kerala])
        with mock.patch.object(svc, "_conflicts", return_value=[]):  # simulate losing the race
            with self.assertRaises(svc.AssignmentConflict):
                self.contact("B", states=[self.kerala])
        self.assertEqual(WhatsAppStateAssignment.objects.filter(active_state=self.kerala).count(), 1)
        self.assertEqual(WhatsAppContact.objects.count(), 1)

    def test_db_unique_constraint_direct(self):
        from django.db import IntegrityError, transaction
        a = self.contact("A", states=[self.kerala])
        b = self.contact("B", states=[self.goa])
        with self.assertRaises(IntegrityError), transaction.atomic():
            WhatsAppStateAssignment.objects.filter(contact=b).update(active_state=self.kerala)


class ResolutionTests(Base):
    def test_resolves_only_own_state(self):
        self.contact("Kerala", "9876543210", states=[self.kerala])
        self.contact("TN", "9123456780", states=[self.tn])
        r = self.resolve(self.user)
        self.assertEqual(r.json(), {"available": True, "number": "919876543210"})
        self.assertEqual(self.resolve(self.tn_user).json()["number"], "919123456780")
        self.assertNotIn("9123456780", self.resolve(self.user).content.decode())
        self.assertEqual(r["Cache-Control"], "no-store")

    def test_ignores_request_parameters(self):
        self.contact("TN", "9123456780", states=[self.tn])
        c = Client()
        c.force_login(self.user)
        r = c.get(reverse("web:whatsapp_resolve"), {"state": self.tn.pk, "centre": 99, "state_id": "tamilnadu"})
        self.assertFalse(r.json()["available"])

    def test_unavailable_cases(self):
        r = self.resolve(self.user)  # no assignment
        self.assertEqual(r.json(), {"available": False, "message": "WhatsApp support is not available for your state yet."})
        k = self.contact("K", states=[self.kerala])
        svc.set_contact_active(k, False)  # inactive
        self.assertFalse(self.resolve(self.user).json()["available"])
        odd_user, _ = make_centre("odd", 9300000009, "assam")  # no AddState row
        self.assertFalse(self.resolve(odd_user).json()["available"])

    def test_access_control(self):
        url = reverse("web:whatsapp_resolve")
        self.assertEqual(Client().get(url).status_code, 302)
        for usertype in ("subcentre", "State", "HeadOffice"):
            u = User.objects.create_user(username=f"x{usertype}", password="x", usertype=usertype)
            c = Client()
            c.force_login(u)
            r = c.get(url)
            self.assertEqual(r.status_code, 302, usertype)
        self.assertEqual(Client().post(url).status_code, 302)
        c = Client()
        c.force_login(self.user)
        self.assertEqual(c.post(url).status_code, 405)


class AdminTests(Base):
    PAGES = ["web:whatsapp_list", "web:whatsapp_add"]

    def test_admin_and_head_office_access(self):
        for u in (self.adm, self.ho):
            c = Client()
            c.force_login(u)
            for n in self.PAGES:
                self.assertEqual(c.get(reverse(n)).status_code, 200, (u.username, n))
            self.assertContains(c.get(reverse("web:whatsapp_list")), "WhatsApp Contact Management")

    def test_centre_subcentre_blocked(self):
        sub, _ = make_centre("subz", 9300000020, usertype="subcentre")
        k = self.contact("K", states=[self.kerala])
        urls = [reverse(n) for n in self.PAGES] + [reverse("web:whatsapp_edit", args=[k.pk])]
        for u in (self.user, sub):
            c = Client()
            c.force_login(u)
            for url in urls:
                r = c.get(url)
                self.assertEqual(r.status_code, 302, (u.username, url))
                self.assertNotIn("whatsapp-contacts", r["Location"])
            r = c.post(reverse("web:whatsapp_toggle", args=[k.pk]), {"action": "deactivate"})
            self.assertEqual(r.status_code, 302)
            k.refresh_from_db()
            self.assertTrue(k.is_active)

    def test_toggle_is_post_only(self):
        k = self.contact("K", states=[self.kerala])
        c = Client()
        c.force_login(self.ho)
        url = reverse("web:whatsapp_toggle", args=[k.pk])
        self.assertEqual(c.get(url).status_code, 405)
        c.post(url, {"action": "deactivate"})
        k.refresh_from_db()
        self.assertFalse(k.is_active)
        self.assertFalse(self.resolve(self.user).json()["available"])  # immediately unavailable
        c.post(url, {"action": "activate"})
        k.refresh_from_db()
        self.assertTrue(k.is_active)
        self.assertTrue(self.resolve(self.user).json()["available"])

    def test_activate_conflict_message_and_no_change(self):
        a = self.contact("A", states=[self.kerala])
        b = self.contact("B", active=False, states=[self.kerala])
        c = Client()
        c.force_login(self.ho)
        r = c.post(reverse("web:whatsapp_toggle", args=[b.pk]), {"action": "activate"}, follow=True)
        self.assertContains(r, 'Kerala is already assigned to &quot;A&quot;')
        b.refresh_from_db()
        self.assertFalse(b.is_active)

    def test_activating_draft_stays_draft(self):
        d = self.contact("D", active=False)
        c = Client()
        c.force_login(self.ho)
        r = c.post(reverse("web:whatsapp_toggle", args=[d.pk]), {"action": "activate"}, follow=True)
        self.assertContains(r, "remains a Draft")
        self.assertFalse(self.resolve(self.user).json()["available"])

    def test_form_conflict_shows_message_and_keeps_input(self):
        self.contact("Support A", states=[self.kerala])
        c = Client()
        c.force_login(self.ho)
        r = c.post(reverse("web:whatsapp_add"), {"label": "B", "whatsapp_number": "9123456780", "is_active": "on", "states": [self.kerala.pk, self.goa.pk]})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Kerala is already assigned to &quot;Support A&quot;')
        self.assertContains(r, 'value="B"')
        self.assertEqual(WhatsAppContact.objects.count(), 1)

    def test_form_saves_draft_and_edit_preserves_assignments(self):
        c = Client()
        c.force_login(self.ho)
        r = c.post(reverse("web:whatsapp_add"), {"label": "Draft", "whatsapp_number": "9876543210", "is_active": "on"}, follow=True)
        self.assertContains(r, "saved as Draft")
        k = self.contact("K", "9111111111", states=[self.kerala])
        r = c.get(reverse("web:whatsapp_edit", args=[k.pk]))
        self.assertContains(r, f'value="{self.kerala.pk}" data-owned="" checked')
        self.assertContains(r, "Select All")
        self.assertContains(r, "Clear All")
        self.assertContains(r, "Kerala")
        c.post(reverse("web:whatsapp_edit", args=[k.pk]), {"label": "K2", "whatsapp_number": "9111111111", "is_active": "on", "states": [self.kerala.pk]})
        self.assertEqual(k.assignments.count(), 1)

    def test_state_warning(self):
        make_centre("k2", 9300000030, "kerala")
        make_centre("k3", 9300000031, "Kerala")
        c = Client()
        c.force_login(self.ho)
        missing = {s.state_name: n for s, n in c.get(reverse("web:whatsapp_list")).context["missing"]}
        self.assertEqual(missing, {"Kerala": 3, "Tamil Nadu": 1})  # Goa has no centres
        k = self.contact("K", states=[self.kerala])
        missing = {s.state_name: n for s, n in c.get(reverse("web:whatsapp_list")).context["missing"]}
        self.assertEqual(missing, {"Tamil Nadu": 1})
        svc.set_contact_active(k, False)
        self.assertIn("Kerala", {s.state_name for s, _ in svc.states_without_active_contact()})
        html = c.get(reverse("web:whatsapp_list")).content.decode()
        self.assertIn("States Without Active WhatsApp Contact", html)


class UiTests(Base):
    def page(self, user):
        c = Client()
        c.force_login(user)
        return c.get(reverse("web:enquiry_new")).content.decode()

    def test_button_only_for_centre_and_enquiry_intact(self):
        html = self.page(self.user)
        self.assertIn('id="waFab"', html)
        self.assertIn('class="eq-fab"', html)  # existing Enquiry button untouched
        self.assertIn(reverse("web:enquiry_new"), html)
        c = Client()
        c.force_login(self.ho)
        self.assertNotContains(c.get(reverse("web:whatsapp_list")), 'id="waFab"')
        for usertype in ("subcentre", "State"):
            u = User.objects.create_user(username=f"ui{usertype}", password="x", usertype=usertype)
            c = Client()
            c.force_login(u)
            r = c.get(reverse("web:enquiry_new"), follow=False)
            self.assertEqual(r.status_code, 302)

    def test_modal_markup_and_fallback_link(self):
        html = self.page(self.user)
        for needle in ('role="dialog"', 'aria-modal="true"', 'maxlength="1000"', "e.key==='Escape'",
                       "body.classList.add('wa-open')", "WhatsApp support is not available for your state yet.",
                       "Contact us through Enquiry", "encodeURIComponent", "'_blank','noopener'", "Get WhatsApp"):
            self.assertIn(needle, html, needle)
        self.assertRegex(html, r'class="wa-link"[^>]*>|<a href="%s" class="wa-link"' % re.escape(reverse("web:enquiry_new")))

    def test_message_is_never_sent_to_server(self):
        html = self.page(self.user)
        script = html[html.index('<script>', html.index('id="waModal"')):]
        script = script[:script.index("</script>")]
        fetches = re.findall(r"fetch\(([^)]*)\)", script)
        self.assertEqual(len(fetches), 1)
        self.assertNotIn("method", script.lower().split("fetch(")[1].split(")")[0].replace("headers", ""))
        for forbidden in ("XMLHttpRequest", "sendBeacon", "FormData", "body:", "console.log"):
            self.assertNotIn(forbidden, script)
        self.assertNotIn("ta.value", script.split("fetch(")[1].split(".catch")[0])

    def test_sidebar_link_admin_only(self):
        c = Client()
        c.force_login(self.ho)
        self.assertContains(c.get(reverse("web:whatsapp_list")), f'href="{reverse("web:whatsapp_list")}"')
        self.assertNotContains(Client_login(self.user).get(reverse("web:enquiry_new")), reverse("web:whatsapp_list"))


def Client_login(user):
    c = Client()
    c.force_login(user)
    return c


@skipUnless(shutil.which("node"), "node not available")
class BrowserLogicTests(TestCase):
    """Run the shipped URL-builder function under Node."""

    def run_js(self, number, message):
        src = (ROOT / "templates/web/franchise/_whatsapp_modal.html").read_text(encoding="utf-8")
        fn = src.split("/*BUILD*/")[1].split("/*END*/")[0]
        code = fn + f"\nprocess.stdout.write(waBuildUrl({json.dumps(number)}, {json.dumps(message)}));"
        out = subprocess.run(["node", "-e", code], capture_output=True, check=True, encoding="utf-8")
        return out.stdout

    def test_empty_message_has_no_text_param(self):
        self.assertEqual(self.run_js("919876543210", ""), "https://wa.me/919876543210")
        self.assertEqual(self.run_js("919876543210", "   \n"), "https://wa.me/919876543210")

    def test_unicode_and_special_characters_encoded(self):
        msg = "സഹായം വേണം & help? #1 வணக்கம்"
        url = self.run_js("919876543210", msg)
        from urllib.parse import parse_qs, urlsplit
        parts = urlsplit(url)
        self.assertEqual(parts.path, "/919876543210")
        self.assertEqual(parse_qs(parts.query)["text"], [msg])
        self.assertNotIn(" ", url)
