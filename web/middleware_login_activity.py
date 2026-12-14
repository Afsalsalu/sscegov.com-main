import logging
import time

from django.utils import timezone

from . import login_history as lh

logger = logging.getLogger(__name__)
SESSION_MARK = "_clh_last_touch"


class CentreLoginActivityMiddleware:
    """Refresh CentreLoginSession.last_activity_at at most once per interval.

    The throttle lives in the session, so most requests cost no query at all.
    Runs only for authenticated usertype="centre" users.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            self._touch(request)
        except Exception:
            logger.exception("Centre activity tracking failed")
        return self.get_response(request)

    def _touch(self, request):
        user = getattr(request, "user", None)
        if not user or not user.is_authenticated or user.usertype != "centre":
            return
        session = request.session
        key = session.session_key
        if not key:
            return
        now_ts = time.time()
        last = session.get(SESSION_MARK, 0)
        if now_ts - last < lh.ACTIVITY_UPDATE_SECONDS:
            return
        from .models import CentreLoginSession

        CentreLoginSession.objects.filter(
            session_key_hash=lh.hash_session_key(key), logout_at__isnull=True
        ).update(last_activity_at=timezone.now())
        session[SESSION_MARK] = now_ts
