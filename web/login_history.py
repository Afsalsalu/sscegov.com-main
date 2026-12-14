"""Centre login history: signal handlers, helpers and status rules.

Tracking must never interrupt authentication: every handler swallows and
logs its own errors. Passwords are never read, logged or stored.
"""
import hashlib
import ipaddress
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.signals import (
    user_logged_in,
    user_logged_out,
    user_login_failed,
)
from django.dispatch import receiver
from django.utils import timezone

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------
# Central configuration (edit here)
# --------------------------------------------------------------------------
ACTIVE_MINUTES = 10          # "Currently Active": activity within this window
RECENT_MINUTES = 60          # "Recently Active": activity within this window
ACTIVITY_UPDATE_SECONDS = 300  # middleware writes at most once per this period
RETENTION_MONTHS = 24
MAX_USER_AGENT = 300
MAX_USERNAME = 255

STATUS_ACTIVE = "active"
STATUS_RECENT = "recent"
STATUS_INACTIVE = "inactive"      # open session, no activity for > RECENT window
STATUS_LOGGED_OUT = "logged_out"
STATUS_EXPIRED = "expired"
STATUS_NEVER = "never"
STATUS_UNTRACKED = "untracked"    # logged in before tracking was introduced
STATUS_LABELS = {
    STATUS_ACTIVE: "Currently Active",
    STATUS_RECENT: "Recently Active",
    STATUS_INACTIVE: "Inactive",
    STATUS_LOGGED_OUT: "Logged Out",
    STATUS_EXPIRED: "Session Expired",
    STATUS_NEVER: "Never Logged In",
    STATUS_UNTRACKED: "Before tracking",
}
STATUS_FILTER_CHOICES = [
    (STATUS_ACTIVE, STATUS_LABELS[STATUS_ACTIVE]),
    (STATUS_RECENT, STATUS_LABELS[STATUS_RECENT]),
    (STATUS_INACTIVE, STATUS_LABELS[STATUS_INACTIVE]),
    (STATUS_LOGGED_OUT, STATUS_LABELS[STATUS_LOGGED_OUT]),
    (STATUS_EXPIRED, STATUS_LABELS[STATUS_EXPIRED]),
    (STATUS_NEVER, STATUS_LABELS[STATUS_NEVER]),
]


def active_cutoff(now=None):
    return (now or timezone.now()) - timedelta(minutes=ACTIVE_MINUTES)


def recent_cutoff(now=None):
    return (now or timezone.now()) - timedelta(minutes=RECENT_MINUTES)


def session_status(session, now=None):
    """Status of one CentreLoginSession, derived from recorded activity only."""
    now = now or timezone.now()
    if session.logout_at:
        return STATUS_LOGGED_OUT
    if session.expires_at and session.expires_at <= now:
        return STATUS_EXPIRED
    if session.last_activity_at >= active_cutoff(now):
        return STATUS_ACTIVE
    if session.last_activity_at >= recent_cutoff(now):
        return STATUS_RECENT
    return STATUS_INACTIVE


# --------------------------------------------------------------------------
# Request helpers
# --------------------------------------------------------------------------
def hash_session_key(session_key):
    return hashlib.sha256(session_key.encode("utf-8")).hexdigest()


def client_ip(request):
    """Best-effort client IP.

    gunicorn listens on a unix socket, so REMOTE_ADDR is empty and the proxy
    header is the only source. Only the right-most entry (the one appended by
    our own proxy) is used, never the left-most, client-controlled one.
    Set LOGIN_HISTORY_IP_HEADER = "" to disable header use.
    """
    header = getattr(settings, "LOGIN_HISTORY_IP_HEADER", "HTTP_X_FORWARDED_FOR")
    candidates = []
    if header:
        raw = request.META.get(header, "")
        if raw:
            candidates.append(raw.split(",")[-1].strip())
    candidates.append(request.META.get("REMOTE_ADDR", ""))
    for value in candidates:
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            continue
    return None


def user_agent(request):
    return request.META.get("HTTP_USER_AGENT", "")[:MAX_USER_AGENT]


def centre_profile_for(user):
    """CentreUserAccount of a real centre user, else None."""
    if user is None or getattr(user, "usertype", None) != "centre":
        return None
    try:
        return user.centre
    except Exception:  # RelatedObjectDoesNotExist (orphan centre user)
        return None


def _find_user(username):
    username = (username or "").strip()
    if not username:
        return None
    User = get_user_model()
    return User.objects.filter(username__iexact=username).first()


# --------------------------------------------------------------------------
# Failure recording (shared by the signal and the CAPTCHA path)
# --------------------------------------------------------------------------
def record_failure(request, username, reason):
    """Store one failed attempt. Never receives or stores a password."""
    from .models import CentreLoginFailure

    try:
        username = (username or "")[:MAX_USERNAME]
        user = _find_user(username)
        centre = None
        if user is not None:
            if user.usertype != "centre":
                return None  # only centre accounts (or unknown names) are tracked
            centre = centre_profile_for(user)
            if reason == CentreLoginFailure.REASON_INVALID and (
                not user.is_active or (centre is not None and not centre.is_active)
            ):
                reason = CentreLoginFailure.REASON_INACTIVE
        return CentreLoginFailure.objects.create(
            username_attempted=username,
            centre=centre,
            user=user,
            ip_address=client_ip(request) if request is not None else None,
            user_agent=user_agent(request) if request is not None else "",
            failure_reason=reason,
        )
    except Exception:
        logger.exception("Could not record centre login failure")
        return None


def record_captcha_failure(request):
    """Called from login_view when the form (CAPTCHA) validation fails."""
    from .models import CentreLoginFailure

    try:
        username = request.POST.get("username", "")
    except Exception:
        username = ""
    return record_failure(request, username, CentreLoginFailure.REASON_CAPTCHA)


# --------------------------------------------------------------------------
# Signal handlers
# --------------------------------------------------------------------------
@receiver(user_logged_in)
def on_user_logged_in(sender, request, user, **kwargs):
    try:
        centre = centre_profile_for(user)
        if centre is None or request is None:
            return
        session = getattr(request, "session", None)
        key = getattr(session, "session_key", None)
        if not key:
            return
        from .models import CentreLoginSession

        now = timezone.now()
        CentreLoginSession.objects.update_or_create(
            session_key_hash=hash_session_key(key),
            defaults={
                "centre": centre,
                "user": user,
                "login_at": now,
                "logout_at": None,
                "logout_reason": "",
                "last_activity_at": now,
                "expires_at": now + timedelta(seconds=session.get_expiry_age()),
                "ip_address": client_ip(request),
                "user_agent": user_agent(request),
            },
        )
    except Exception:
        logger.exception("Could not record centre login")


@receiver(user_logged_out)
def on_user_logged_out(sender, request, user, **kwargs):
    try:
        if request is None or centre_profile_for(user) is None:
            return
        key = getattr(getattr(request, "session", None), "session_key", None)
        if not key:
            return
        from .models import CentreLoginSession

        match = getattr(request, "resolver_match", None)
        reason = (
            CentreLoginSession.LOGOUT_PASSWORD_CHANGE
            if match and match.url_name == "change_password"
            else CentreLoginSession.LOGOUT_USER
        )
        CentreLoginSession.objects.filter(
            session_key_hash=hash_session_key(key), logout_at__isnull=True
        ).update(logout_at=timezone.now(), logout_reason=reason)
    except Exception:
        logger.exception("Could not record centre logout")


@receiver(user_login_failed)
def on_user_login_failed(sender, credentials, request=None, **kwargs):
    """Invalid username/password on the centre login page only."""
    try:
        match = getattr(request, "resolver_match", None)
        if match is None or match.url_name != "login_view":
            return  # exam login, Django admin, etc. are not tracked here
        from .models import CentreLoginFailure

        # Only the username is read; the password in `credentials` is ignored.
        record_failure(request, (credentials or {}).get("username", ""), CentreLoginFailure.REASON_INVALID)
    except Exception:
        logger.exception("Could not handle login failure signal")
