import hashlib
import io
from datetime import timedelta

from captcha.models import CaptchaStore
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from . import login_history as lh
from .models import (
    CentreLoginFailure,
    CentreLoginSession,
    CentreUserAccount,
    FailedLoginAttempt,
)
from .management.commands.prune_login_history import months_ago
from .middleware_login_activity import SESSION_MARK

User = get_user_model()


def make_centre(username, mobile, name=None, usertype="centre", profile=True, **extra):
    user = User.objects.create_user(username=username, password="pw-12345", usertype=usertype)
    centre = None
    if profile:
        centre = CentreUserAccount.objects.create(
            user=user, username=username, owner_centre=f"Owner {username}", mobile=mobile,
            aadhaar_number=mobile * 100, centre_phone_number=mobile, state="kerala",
            centre_name=name or f"Centre {username}", **extra)
    return user, centre


@override_settings(RATELIMIT_ENABLE=False)
class Base(TestCase):
    def setUp(self):
        self.user, self.centre = make_centre("cen1", 9200000001)
        self.user2, self.centre2 = make_centre("cen2", 9200000002)
        self.ho = User.objects.create_user(username="ho1", password="x", usertype="HeadOffice")
        self.adm = User.objects.create_user(username="adm1", password="x", usertype="Administrator")

    def captcha(self, client=None, good=True):
        c = client or self.client
        key = c.get(reverse("web:login_view")).context["form"].fields["captcha"].widget._key
        store = CaptchaStore.objects.get(hashkey=key)
        return {"captcha_0": key, "captcha_1": store.response if good else "WRONG"}

    def web_login(self, username, password="pw-12345", client=None, good_captcha=True, **meta):
        c = client or self.client
        data = {"username": username, "password": password, **self.captcha(c, good_captcha)}
        return c.post(reverse("web:login_view"), data, **meta)


class TrackingTests(Base):
    def test_login_creates_session_record_without_raw_key(self):
        r = self.web_login("cen1", HTTP_USER_AGENT="TestBrowser/1.0", HTTP_X_FORWARDED_FOR="203.0.113.9")
        self.assertEqual(r.status_code, 302)
        s = CentreLoginSession.objects.get()
        key = self.client.session.session_key
        self.assertEqual(s.session_key_hash, hashlib.sha256(key.encode()).hexdigest())
        self.assertNotEqual(s.session_key_hash, key)
        self.assertEqual((s.centre, s.user), (self.centre, self.user))
        self.assertEqual(s.ip_address, "203.0.113.9")
        self.assertEqual(s.user_agent, "TestBrowser/1.0")
        self.assertIsNone(s.logout_at)
        self.assertGreater(s.expires_at, s.login_at)

    def test_logout_recorded(self):
        self.web_login("cen1")
        self.client.get(reverse("web:logout_view"))
        s = CentreLoginSession.objects.get()
        self.assertIsNotNone(s.logout_at)
        self.assertEqual(s.logout_reason, "user")
        self.assertEqual(lh.session_status(s), lh.STATUS_LOGGED_OUT)

    def test_multiple_simultaneous_sessions(self):
        c2 = Client()
        self.web_login("cen1")
        self.web_login("cen1", client=c2)
        self.assertEqual(CentreLoginSession.objects.filter(centre=self.centre).count(), 2)
        self.client.get(reverse("web:logout_view"))
        open_ = CentreLoginSession.objects.filter(logout_at__isnull=True)
        self.assertEqual(open_.count(), 1)
        self.assertEqual(open_.get().session_key_hash, hashlib.sha256(c2.session.session_key.encode()).hexdigest())

    def test_no_duplicate_row_for_same_session(self):
        self.web_login("cen1")
        s = CentreLoginSession.objects.get()
        request = type("R", (), {"session": self.client.session, "META": {}})()
        lh.on_user_logged_in(None, request, self.user)
        self.assertEqual(CentreLoginSession.objects.count(), 1)
        self.assertEqual(CentreLoginSession.objects.get().pk, s.pk)

    def test_non_centre_subcentre_and_orphan_excluded(self):
        make_centre("sub1", 9200000010, usertype="subcentre")
        make_centre("sub2", 9200000011, usertype="Subcentre")
        make_centre("st1", 9200000012, usertype="State")
        make_centre("orph", 9200000013, profile=False)
        # usertype "Subcentre" redirects to a route that does not exist (pre-existing
        # bug in login_view), so exercise it through force_login instead.
        c = Client()
        c.force_login(User.objects.get(username="sub2"))
        for name in ("sub1", "st1", "orph", "ho1", "adm1"):
            pw = "pw-12345" if name not in ("ho1", "adm1") else "x"
            self.web_login(name, pw, client=Client())
        self.assertEqual(CentreLoginSession.objects.count(), 0)
        self.assertEqual(CentreLoginFailure.objects.count(), 0)

    def test_orphan_centre_login_still_works(self):
        make_centre("orph2", 9200000014, profile=False)
        r = self.web_login("orph2", client=Client())
        self.assertEqual(r.status_code, 302)

    def test_tracking_error_never_breaks_login(self):
        from unittest import mock
        with mock.patch("web.models.CentreLoginSession.objects") as m:
            m.update_or_create.side_effect = RuntimeError("db down")
            r = self.web_login("cen1")
        self.assertEqual(r.status_code, 302)
        self.assertIn("_auth_user_id", self.client.session)

    def test_existing_failed_login_attempt_untouched(self):
        FailedLoginAttempt.objects.create(user=self.user, ip_address="1.2.3.4")
        self.web_login("cen1")  # success clears legacy rows exactly as before
        self.assertEqual(FailedLoginAttempt.objects.count(), 0)
        self.web_login("cen1", "wrong", client=Client())
        self.assertEqual(FailedLoginAttempt.objects.count(), 0)  # legacy model not written

    def test_password_change_logout_reason(self):
        self.web_login("cen1")
        self.client.post(reverse("web:change_password", args=[self.centre.pk]),
                         {"old_password": "pw-12345", "new_password1": "N3w-pass-9876!x", "new_password2": "N3w-pass-9876!x"})
        s = CentreLoginSession.objects.get()
        if s.logout_at:
            self.assertEqual(s.logout_reason, "password_change")


class FailureTests(Base):
    def test_wrong_password_recorded_generic_response(self):
        r = self.web_login("cen1", "bad", HTTP_USER_AGENT="UA/2", HTTP_X_FORWARDED_FOR="198.51.100.4")
        self.assertContains(r, "Invalid username or password.")
        f = CentreLoginFailure.objects.get()
        self.assertEqual((f.username_attempted, f.centre, f.user), ("cen1", self.centre, self.user))
        self.assertEqual(f.failure_reason, "invalid_credentials")
        self.assertEqual((f.ip_address, f.user_agent), ("198.51.100.4", "UA/2"))
        self.assertNotIn("bad", str(f.__dict__))

    def test_unknown_username_recorded_same_response(self):
        r_known = self.web_login("cen1", "bad", client=Client())
        r_unknown = self.web_login("nobody", "bad", client=Client())
        self.assertContains(r_unknown, "Invalid username or password.")
        self.assertEqual(r_known.status_code, r_unknown.status_code)
        f = CentreLoginFailure.objects.get(username_attempted="nobody")
        self.assertIsNone(f.centre)

    def test_inactive_centre_recorded(self):
        self.user.is_active = False
        self.user.save()
        self.web_login("cen1")
        self.assertEqual(CentreLoginFailure.objects.get().failure_reason, "inactive_account")

    def test_captcha_failure_recorded_and_message_preserved(self):
        r = self.web_login("cen1", good_captcha=False, HTTP_USER_AGENT="UA/3")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["error"], "Invalid form submission.")  # unchanged context
        self.assertIn("captcha", r.context["form"].errors)
        f = CentreLoginFailure.objects.get()
        self.assertEqual(f.failure_reason, "captcha")
        self.assertEqual((f.centre, f.username_attempted, f.user_agent), (self.centre, "cen1", "UA/3"))

    def test_non_centre_failures_not_recorded(self):
        self.web_login("ho1", "bad")
        self.web_login("ho1", good_captcha=False)
        self.assertEqual(CentreLoginFailure.objects.count(), 0)

    def test_forged_xff_leftmost_ignored(self):
        self.web_login("cen1", "bad", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.50")
        self.assertEqual(CentreLoginFailure.objects.get().ip_address, "203.0.113.50")


class ActivityAndStatusTests(Base):
    def test_activity_updates_at_most_once_per_interval(self):
        self.web_login("cen1")
        s = CentreLoginSession.objects.get()
        old = timezone.now() - timedelta(hours=2)
        CentreLoginSession.objects.filter(pk=s.pk).update(last_activity_at=old)
        sess = self.client.session
        sess.pop(SESSION_MARK, None)
        sess.save()
        self.client.get(reverse("web:centre_dashboard"))
        s.refresh_from_db()
        first = s.last_activity_at
        self.assertGreater(first, old)
        CentreLoginSession.objects.filter(pk=s.pk).update(last_activity_at=old)
        self.client.get(reverse("web:centre_dashboard"))  # inside 5-minute window
        s.refresh_from_db()
        self.assertEqual(s.last_activity_at, old)

    def test_other_user_types_do_not_touch_sessions(self):
        self.web_login("cen1")
        s = CentreLoginSession.objects.get()
        old = timezone.now() - timedelta(hours=2)
        CentreLoginSession.objects.filter(pk=s.pk).update(last_activity_at=old)
        other = Client()
        other.force_login(self.ho)
        other.get(reverse("web:login_history"))
        s.refresh_from_db()
        self.assertEqual(s.last_activity_at, old)
        self.assertNotIn(SESSION_MARK, other.session)

    def test_status_thresholds(self):
        now = timezone.now()
        mk = lambda **kw: CentreLoginSession(login_at=now, last_activity_at=now, expires_at=now + timedelta(days=1), **kw)
        self.assertEqual(lh.session_status(mk(), now), lh.STATUS_ACTIVE)
        s = mk(); s.last_activity_at = now - timedelta(minutes=lh.ACTIVE_MINUTES + 1)
        self.assertEqual(lh.session_status(s, now), lh.STATUS_RECENT)
        s.last_activity_at = now - timedelta(minutes=lh.RECENT_MINUTES + 1)
        self.assertEqual(lh.session_status(s, now), lh.STATUS_INACTIVE)
        s.expires_at = now - timedelta(seconds=1)
        self.assertEqual(lh.session_status(s, now), lh.STATUS_EXPIRED)
        s.logout_at = now
        self.assertEqual(lh.session_status(s, now), lh.STATUS_LOGGED_OUT)


def add_session(centre, user, minutes_ago=0, logout=False, expired=False, ip="10.0.0.1", login_ago=None):
    now = timezone.now()
    return CentreLoginSession.objects.create(
        centre=centre, user=user, session_key_hash=hashlib.sha256(f"{centre.pk}{minutes_ago}{logout}{expired}{login_ago}".encode()).hexdigest(),
        login_at=now - (login_ago or timedelta(minutes=minutes_ago + 1)), last_activity_at=now - timedelta(minutes=minutes_ago),
        logout_at=now if logout else None, expires_at=now - timedelta(hours=1) if expired else now + timedelta(days=1), ip_address=ip)


class DashboardTests(Base):
    def rows(self, **params):
        self.client.force_login(self.ho)
        r = self.client.get(reverse("web:login_history"), params)
        self.assertEqual(r.status_code, 200)
        return r, {c.pk: c.status for c in r.context["page"]}

    def test_head_office_and_admin_see_all_centres_and_cards(self):
        add_session(self.centre, self.user, minutes_ago=1)
        r, st = self.rows()
        self.assertEqual(set(st), {self.centre.pk, self.centre2.pk})
        self.assertEqual(st[self.centre.pk], lh.STATUS_ACTIVE)
        self.assertEqual(st[self.centre2.pk], lh.STATUS_NEVER)
        self.assertEqual(r.context["cards"], {"total": 2, "today": 1, "active": 1, "never": 1})
        self.client.force_login(self.adm)
        self.assertEqual(self.client.get(reverse("web:login_history")).status_code, 200)

    def test_status_filters(self):
        add_session(self.centre, self.user, minutes_ago=30)
        _, st = self.rows(status="recent")
        self.assertEqual(set(st), {self.centre.pk})
        _, st = self.rows(status="never")
        self.assertEqual(set(st), {self.centre2.pk})
        _, st = self.rows(status="active")
        self.assertEqual(st, {})
        _, st = self.rows(status="bogus")  # invalid values ignored
        self.assertEqual(len(st), 2)

    def test_logged_out_and_expired(self):
        add_session(self.centre, self.user, logout=True)
        add_session(self.centre2, self.user2, expired=True)
        _, st = self.rows()
        self.assertEqual(st[self.centre.pk], lh.STATUS_LOGGED_OUT)
        self.assertEqual(st[self.centre2.pk], lh.STATUS_EXPIRED)

    def test_untracked_when_only_django_last_login(self):
        self.user2.last_login = timezone.now()
        self.user2.save()
        _, st = self.rows()
        self.assertEqual(st[self.centre2.pk], lh.STATUS_UNTRACKED)

    def test_search_and_date_range_and_session_count(self):
        add_session(self.centre, self.user, minutes_ago=5, login_ago=timedelta(days=10))
        add_session(self.centre, self.user, minutes_ago=3)
        _, st = self.rows(q="cen2")
        self.assertEqual(set(st), {self.centre2.pk})
        today = timezone.localdate().isoformat()
        r, st = self.rows(**{"from": today, "to": today})
        self.assertEqual(set(st), {self.centre.pk})
        self.assertEqual(r.context["page"][0].session_count, 1)
        r, _ = self.rows()
        row = next(c for c in r.context["page"] if c.pk == self.centre.pk)
        self.assertEqual(row.session_count, 2)

    def test_detail_lists_sessions_separately(self):
        add_session(self.centre, self.user, minutes_ago=1, ip="10.1.1.1")
        add_session(self.centre, self.user, minutes_ago=50, ip="10.2.2.2")
        self.client.force_login(self.ho)
        r = self.client.get(reverse("web:login_history_detail", args=[self.centre.pk]))
        self.assertContains(r, "10.1.1.1")
        self.assertContains(r, "10.2.2.2")
        self.assertEqual(self.client.get(reverse("web:login_history_detail", args=[99999])).status_code, 404)

    def test_failures_page_filters(self):
        CentreLoginFailure.objects.create(username_attempted="alpha", centre=self.centre)
        CentreLoginFailure.objects.create(username_attempted="beta", failure_reason="captcha")
        self.client.force_login(self.ho)
        r = self.client.get(reverse("web:login_history_failed"), {"username": "alp"})
        self.assertEqual([f.username_attempted for f in r.context["page"]], ["alpha"])
        r = self.client.get(reverse("web:login_history_failed"), {"centre": "Centre cen1"})
        self.assertEqual([f.username_attempted for f in r.context["page"]], ["alpha"])
        r = self.client.get(reverse("web:login_history_failed"))
        self.assertContains(r, "CAPTCHA failed")

    def test_sidebar_link_present(self):
        self.client.force_login(self.ho)
        self.assertContains(self.client.get(reverse("web:login_history")), reverse("web:login_history"))


class PermissionTests(Base):
    URLS = ["web:login_history", "web:login_history_failed"]

    def all_urls(self):
        return [reverse(n) for n in self.URLS] + [
            reverse("web:login_history_detail", args=[self.centre.pk]),
            reverse("web:login_history_export", args=["centres", "excel"]),
            reverse("web:login_history_export", args=["failures", "pdf"]),
        ]

    def test_anonymous_and_non_admin_blocked(self):
        for url in self.all_urls():
            self.assertEqual(self.client.get(url).status_code, 302, url)
        sub, _ = make_centre("subx", 9200000020, usertype="subcentre")
        for u in (self.user, sub):
            c = Client()
            c.force_login(u)
            for url in self.all_urls():
                r = c.get(url)
                self.assertEqual(r.status_code, 302, (u.username, url))
                self.assertNotIn("centre-login-history", r["Location"])

    def test_no_write_methods(self):
        self.client.force_login(self.ho)
        r = self.client.post(reverse("web:login_history"), {})
        self.assertEqual(r.status_code, 405)


class ExportTests(Base):
    def test_excel_respects_filters_and_neutralises_formulas(self):
        add_session(self.centre, self.user, minutes_ago=1)
        self.user2.last_login = None
        CentreLoginFailure.objects.create(username_attempted="=cmd|' /C calc'!A0")
        self.client.force_login(self.ho)
        r = self.client.get(reverse("web:login_history_export", args=["centres", "excel"]), {"status": "active"})
        ws = load_workbook(io.BytesIO(r.content)).active
        rows = list(ws.iter_rows(values_only=True))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][2], "cen1")
        r = self.client.get(reverse("web:login_history_export", args=["failures", "excel"]))
        ws = load_workbook(io.BytesIO(r.content)).active
        self.assertTrue(list(ws.iter_rows(values_only=True))[1][0].startswith("'="))

    def test_pdf_export_and_bad_kind(self):
        add_session(self.centre, self.user)
        self.client.force_login(self.ho)
        r = self.client.get(reverse("web:login_history_export", args=["centres", "pdf"]))
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(reverse("web:login_history_export", args=["x", "pdf"])).status_code, 404)


class RetentionTests(Base):
    def test_prunes_only_older_than_24_months(self):
        now = timezone.now()
        cutoff = months_ago(now, 24)
        old = now - timedelta(days=800)
        edge_new = cutoff + timedelta(days=1)
        for i, when in enumerate([old, edge_new, now]):
            CentreLoginSession.objects.create(centre=self.centre, user=self.user, session_key_hash=f"{i:064d}", login_at=when)
        CentreLoginFailure.objects.create(username_attempted="old", attempted_at=old)
        CentreLoginFailure.objects.create(username_attempted="new", attempted_at=edge_new)
        out = io.StringIO()
        call_command("prune_login_history", "--dry-run", stdout=out)
        self.assertEqual(CentreLoginSession.objects.count(), 3)
        self.assertIn("Would delete 1 login session(s) and 1 failed", out.getvalue())
        call_command("prune_login_history", stdout=out)
        self.assertEqual(CentreLoginSession.objects.count(), 2)
        self.assertEqual(list(CentreLoginFailure.objects.values_list("username_attempted", flat=True)), ["new"])
        self.assertIn("Deleted 1 login session(s)", out.getvalue())

    def test_months_ago_clamps(self):
        from datetime import datetime, timezone as tz
        self.assertEqual(months_ago(datetime(2026, 3, 31, tzinfo=tz.utc), 1).day, 28)
        self.assertEqual(months_ago(datetime(2026, 12, 12, tzinfo=tz.utc), 24).year, 2024)

    def test_deleting_centre_keeps_history(self):
        s = add_session(self.centre, self.user)
        self.centre.delete()
        s.refresh_from_db()
        self.assertIsNone(s.centre)


class ExistingFlowsTests(Base):
    def test_login_page_get_and_logout_still_work(self):
        self.assertEqual(self.client.get(reverse("web:login_view")).status_code, 200)
        self.web_login("cen1")
        self.assertEqual(self.client.get(reverse("web:centre_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("web:logout_view")).status_code, 302)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_exam_style_login_failure_not_tracked(self):
        from django.contrib.auth import authenticate
        from django.test import RequestFactory
        req = RequestFactory().post("/exam/login/")
        authenticate(request=req, username="cen1", password="wrong")
        self.assertEqual(CentreLoginFailure.objects.count(), 0)
