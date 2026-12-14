import io
from datetime import datetime, time, timedelta

from django.core.paginator import Paginator
from django.db.models import Count, Exists, F, Max, OuterRef, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.timezone import localtime
from django.views import View

from . import login_history as lh
from .models import CentreLoginFailure, CentreLoginSession, CentreUserAccount
from .views import AdminOrHeadOfficeRequiredMixin

PAGE_SIZE = 25
EXPORT_LIMIT = 20000
VALID_STATUSES = {k for k, _ in lh.STATUS_FILTER_CHOICES}


# ------------------------------------------------------------------ filters
def _date(value):
    return parse_date(value) if value else None


def _day_start(d):
    return timezone.make_aware(datetime.combine(d, time.min))


def _range(params):
    """(start_dt, end_dt_exclusive, cleaned from/to strings), validated."""
    d_from, d_to = _date(params.get("from")), _date(params.get("to"))
    if d_from and d_to and d_from > d_to:
        d_from, d_to = d_to, d_from
    start = _day_start(d_from) if d_from else None
    end = _day_start(d_to + timedelta(days=1)) if d_to else None
    return start, end, (d_from.isoformat() if d_from else ""), (d_to.isoformat() if d_to else "")


def _clean_text(params, key, limit=100):
    return (params.get(key) or "").strip()[:limit]


def centre_queryset(params, now=None):
    """Centre-wise rows with session aggregates. Only usertype='centre' profiles."""
    now = now or timezone.now()
    start, end, _, _ = _range(params)
    in_range = Q()
    if start:
        in_range &= Q(login_sessions__login_at__gte=start)
    if end:
        in_range &= Q(login_sessions__login_at__lt=end)
    open_q = Q(login_sessions__logout_at__isnull=True) & (
        Q(login_sessions__expires_at__isnull=True) | Q(login_sessions__expires_at__gt=now)
    )
    latest = CentreLoginSession.objects.filter(centre=OuterRef("pk")).order_by("-login_at", "-id")
    qs = (
        CentreUserAccount.objects.filter(user__usertype="centre")
        .select_related("user")
        .annotate(
            session_count=Count("login_sessions", filter=in_range, distinct=True),
            last_login_at=Max("login_sessions__login_at"),
            last_activity=Max("login_sessions__last_activity_at"),
            active_n=Count("login_sessions", filter=open_q & Q(login_sessions__last_activity_at__gte=lh.active_cutoff(now)), distinct=True),
            recent_n=Count("login_sessions", filter=open_q & Q(login_sessions__last_activity_at__gte=lh.recent_cutoff(now)), distinct=True),
            open_n=Count("login_sessions", filter=open_q, distinct=True),
            total_n=Count("login_sessions", distinct=True),
            latest_logout=Subquery(latest.values("logout_at")[:1]),
            last_ip=Subquery(latest.values("ip_address")[:1]),
        )
        .annotate(shown_last_login=Coalesce("last_login_at", "user__last_login"))
    )
    if start or end:
        qs = qs.filter(session_count__gt=0)
    return qs


def row_status(c):
    """Centre-level status from the annotations above."""
    if c.active_n:
        return lh.STATUS_ACTIVE
    if c.recent_n:
        return lh.STATUS_RECENT
    if c.open_n:
        return lh.STATUS_INACTIVE
    if c.total_n:
        return lh.STATUS_LOGGED_OUT if c.latest_logout else lh.STATUS_EXPIRED
    return lh.STATUS_UNTRACKED if c.user and c.user.last_login else lh.STATUS_NEVER


def apply_status_filter(qs, status):
    if status == lh.STATUS_ACTIVE:
        return qs.filter(active_n__gt=0)
    if status == lh.STATUS_RECENT:
        return qs.filter(active_n=0, recent_n__gt=0)
    if status == lh.STATUS_INACTIVE:
        return qs.filter(recent_n=0, open_n__gt=0)
    if status == lh.STATUS_LOGGED_OUT:
        return qs.filter(open_n=0, total_n__gt=0, latest_logout__isnull=False)
    if status == lh.STATUS_EXPIRED:
        return qs.filter(open_n=0, total_n__gt=0, latest_logout__isnull=True)
    if status == lh.STATUS_NEVER:
        return qs.filter(total_n=0, user__last_login__isnull=True)
    return qs


def filtered_centres(params):
    qs = centre_queryset(params)
    q = _clean_text(params, "q")
    if q:
        cond = Q(centre_name__icontains=q) | Q(name__icontains=q) | Q(username__icontains=q) | Q(user__username__icontains=q)
        if q.isdigit():
            cond |= Q(pk=int(q))
        qs = qs.filter(cond)
    status = params.get("status", "")
    if status in VALID_STATUSES:
        qs = apply_status_filter(qs, status)
    return qs.order_by(F("last_activity").desc(nulls_last=True), "-pk")


def filtered_failures(params):
    qs = CentreLoginFailure.objects.select_related("centre")
    start, end, _, _ = _range(params)
    if start:
        qs = qs.filter(attempted_at__gte=start)
    if end:
        qs = qs.filter(attempted_at__lt=end)
    username = _clean_text(params, "username")
    if username:
        qs = qs.filter(username_attempted__icontains=username)
    centre = _clean_text(params, "centre")
    if centre:
        cond = Q(centre__centre_name__icontains=centre) | Q(centre__name__icontains=centre)
        if centre.isdigit():
            cond |= Q(centre_id=int(centre))
        qs = qs.filter(cond)
    return qs


def _preserved(params, keys):
    return "&".join(f"{k}={params.get(k, '')}" for k in keys if params.get(k))


# -------------------------------------------------------------------- views
class LoginHistoryDashboardView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request):
        now = timezone.now()
        today = _day_start(localtime(now).date())
        centres = CentreUserAccount.objects.filter(user__usertype="centre")
        open_q = Q(logout_at__isnull=True) & (Q(expires_at__isnull=True) | Q(expires_at__gt=now))
        cards = {
            "total": centres.count(),
            "today": centres.filter(Exists(CentreLoginSession.objects.filter(centre=OuterRef("pk"), login_at__gte=today))).count(),
            "active": centres.filter(Exists(CentreLoginSession.objects.filter(open_q, centre=OuterRef("pk"), last_activity_at__gte=lh.active_cutoff(now)))).count(),
            "never": centres.filter(~Exists(CentreLoginSession.objects.filter(centre=OuterRef("pk"))), user__last_login__isnull=True).count(),
        }
        _, _, d_from, d_to = _range(request.GET)
        page = Paginator(filtered_centres(request.GET), PAGE_SIZE).get_page(request.GET.get("page"))
        for c in page:
            c.status = row_status(c)
            c.status_label = lh.STATUS_LABELS[c.status]
        qs = _preserved(request.GET, ("q", "status", "from", "to"))
        return render(request, "web/login_history/dashboard.html", {
            "cards": cards, "page": page, "q": _clean_text(request.GET, "q"),
            "status": request.GET.get("status", ""), "d_from": d_from, "d_to": d_to,
            "status_choices": lh.STATUS_FILTER_CHOICES, "qs": qs,
            "active_minutes": lh.ACTIVE_MINUTES, "recent_minutes": lh.RECENT_MINUTES,
        })


class LoginHistoryDetailView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request, pk):
        centre = get_object_or_404(CentreUserAccount.objects.select_related("user"), pk=pk)
        if centre.user is None or centre.user.usertype != "centre":
            raise Http404
        now = timezone.now()
        sessions = CentreLoginSession.objects.filter(centre=centre)
        start, end, d_from, d_to = _range(request.GET)
        if start:
            sessions = sessions.filter(login_at__gte=start)
        if end:
            sessions = sessions.filter(login_at__lt=end)
        page = Paginator(sessions, PAGE_SIZE).get_page(request.GET.get("page"))
        for s in page:
            s.status = lh.session_status(s, now)
            s.status_label = lh.STATUS_LABELS[s.status]
        return render(request, "web/login_history/detail.html", {
            "centre": centre, "page": page, "d_from": d_from, "d_to": d_to,
            "qs": _preserved(request.GET, ("from", "to")),
            "failures": CentreLoginFailure.objects.filter(centre=centre)[:10],
        })


class LoginFailureListView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request):
        _, _, d_from, d_to = _range(request.GET)
        page = Paginator(filtered_failures(request.GET), PAGE_SIZE).get_page(request.GET.get("page"))
        return render(request, "web/login_history/failures.html", {
            "page": page, "d_from": d_from, "d_to": d_to,
            "username": _clean_text(request.GET, "username"),
            "centre": _clean_text(request.GET, "centre"),
            "qs": _preserved(request.GET, ("username", "centre", "from", "to")),
        })


# ------------------------------------------------------------------- export
def _safe_cell(value):
    """Neutralise spreadsheet formula injection from user-supplied text."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _fmt(dt):
    return localtime(dt).strftime("%d %b %Y %H:%M") if dt else ""


def _export_rows(kind, params):
    if kind == "centres":
        headers = ["Centre ID", "Centre Name", "Username", "Last Login", "Last Activity", "Status", "IP Address", "Sessions"]
        rows = []
        for c in filtered_centres(params)[:EXPORT_LIMIT]:
            rows.append([
                f"{c.pk:06d}", c.centre_name or c.name or "", c.user.username if c.user else "",
                _fmt(c.shown_last_login), _fmt(c.last_activity),
                lh.STATUS_LABELS[row_status(c)], c.last_ip or "", c.session_count,
            ])
        return "Centre Login History", headers, rows
    headers = ["Username Attempted", "Centre", "Attempted At", "IP Address", "User Agent", "Reason"]
    rows = []
    for f in filtered_failures(params)[:EXPORT_LIMIT]:
        rows.append([
            f.username_attempted, (f.centre.centre_name or f.centre.name) if f.centre else "",
            _fmt(f.attempted_at), f.ip_address or "", f.user_agent, f.get_failure_reason_display(),
        ])
    return "Failed Login Attempts", headers, rows


class LoginHistoryExportView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request, kind, fmt):
        if kind not in ("centres", "failures") or fmt not in ("excel", "pdf"):
            raise Http404
        title, headers, rows = _export_rows(kind, request.GET)
        stamp = localtime(timezone.now()).strftime("%Y%m%d_%H%M")
        name = f"{kind}_login_history_{stamp}"
        if fmt == "excel":
            from openpyxl import Workbook

            wb = Workbook()
            ws = wb.active
            ws.title = title[:31]
            ws.append(headers)
            for r in rows:
                ws.append([_safe_cell(v) for v in r])
            buf = io.BytesIO()
            wb.save(buf)
            resp = HttpResponse(
                buf.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
            resp["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
            return resp
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle
        from xml.sax.saxutils import escape

        style = getSampleStyleSheet()["BodyText"]
        style.fontSize = 7
        style.leading = 8.5

        head_style = getSampleStyleSheet()["BodyText"].clone("clh_head", textColor=colors.white, fontSize=7, leading=8.5)

        def cell(v, st=None):
            # Built-in PDF fonts are Latin-only; other scripts show as '?'.
            return Paragraph(escape(str(v).encode("latin-1", "replace").decode("latin-1")), st or style)

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
        data = [[cell(h, head_style) for h in headers]] + [[cell(v) for v in r] for r in rows]
        table = Table(data, repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#007A9B")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        doc.build([Paragraph(escape(title), getSampleStyleSheet()["Title"]), table])
        resp = HttpResponse(buf.getvalue(), content_type="application/pdf")
        resp["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
        return resp
