import logging
from datetime import datetime

from django.core.management.base import BaseCommand
from django.utils import timezone

from web import login_history as lh
from web.models import CentreLoginFailure, CentreLoginSession

logger = logging.getLogger(__name__)


def months_ago(now, months):
    """`now` minus whole calendar months (day clamped to month length)."""
    total = now.year * 12 + (now.month - 1) - months
    year, month = divmod(total, 12)
    month += 1
    for day in (now.day, 30, 29, 28):
        try:
            return now.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    return now


class Command(BaseCommand):
    help = "Delete centre login history older than the retention period (default 24 months)."

    def add_arguments(self, parser):
        parser.add_argument("--months", type=int, default=lh.RETENTION_MONTHS)
        parser.add_argument("--dry-run", action="store_true", help="Only report what would be deleted.")

    def handle(self, *args, **opts):
        months = opts["months"]
        if months < 1:
            self.stderr.write("--months must be at least 1")
            return
        cutoff = months_ago(timezone.now(), months)
        sessions = CentreLoginSession.objects.filter(login_at__lt=cutoff)
        failures = CentreLoginFailure.objects.filter(attempted_at__lt=cutoff)
        n_s, n_f = sessions.count(), failures.count()
        if not opts["dry_run"]:
            sessions.delete()
            failures.delete()
        verb = "Would delete" if opts["dry_run"] else "Deleted"
        msg = f"{verb} {n_s} login session(s) and {n_f} failed attempt(s) older than {cutoff:%Y-%m-%d} ({months} months)."
        logger.info(msg)
        self.stdout.write(msg)
