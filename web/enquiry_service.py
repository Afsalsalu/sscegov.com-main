"""Business logic for the Enquiry & Customer Support module.

Rules: every ticket/message is committed to the database *before* any email
is attempted; an email failure only changes the message's delivery status.
"""
import logging

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from .models import (
    EnquiryMessage,
    EnquirySettings,
    EnquiryStatusHistory,
    EnquiryTicket,
)

logger = logging.getLogger(__name__)

T = EnquiryTicket
M = EnquiryMessage


def centre_for_user(user):
    """Return the CentreUserAccount of a centre user, else None."""
    if not getattr(user, "is_authenticated", False) or user.usertype != "centre":
        return None
    try:
        return user.centre
    except Exception:  # RelatedObjectDoesNotExist
        return None


def centre_email(centre):
    """email -> centre_email -> user.email (first non-blank), else ''."""
    candidates = [
        getattr(centre, "email", None),
        getattr(centre, "centre_email", None),
        getattr(getattr(centre, "user", None), "email", None),
    ]
    for value in candidates:
        value = (value or "").strip()
        if value:
            return value
    return ""


def admin_notification_email():
    return (EnquirySettings.load().admin_notification_email or "").strip()


def _record_status(ticket, new_status, user=None, note=""):
    EnquiryStatusHistory.objects.create(
        ticket=ticket,
        old_status=ticket.status if ticket.pk and ticket.status != new_status else "",
        new_status=new_status,
        changed_by=user,
        note=note,
    )


def _touch(ticket, **fields):
    ticket.last_activity_at = timezone.now()
    for k, v in fields.items():
        setattr(ticket, k, v)
    ticket.save()


def _clean_subject(text):
    return " ".join(str(text).split())


# ------------------------------------------------------------------ email
def _build_email(message):
    ticket = message.ticket
    centre = ticket.centre
    subject = _clean_subject(f"[{ticket.ticket_no}] {ticket.subject}")
    if message.sender_type == M.SENDER_CENTRE:
        header = (
            f"New message from centre: {centre.centre_name or centre.name or ''}\n"
            f"Centre ID: {centre.pk}   Ticket: {ticket.ticket_no}\n"
            f"Status: {ticket.get_status_display()}\n"
        )
        try:
            link = getattr(settings, "SITE_URL", "").rstrip("/") + reverse(
                "web:enquiry_admin_detail", args=[ticket.pk]
            )
            if getattr(settings, "SITE_URL", ""):
                header += f"Open: {link}\n"
        except Exception:
            pass
        subject = "Enquiry " + subject
    else:
        header = (
            f"Head Office replied to your enquiry {ticket.ticket_no}.\n"
            f"Status: {ticket.get_status_display()}\n"
            "Log in to your centre dashboard to continue the conversation.\n"
        )
    body = f"{header}\n----------------------------------------\n{message.body}\n"
    return subject, body


def email_enabled():
    """Master switch for enquiry e-mails (settings.ENQUIRY_EMAIL_NOTIFICATIONS_ENABLED)."""
    return bool(getattr(settings, "ENQUIRY_EMAIL_NOTIFICATIONS_ENABLED", False))


def send_message_email(message):
    """Attempt delivery for one saved message and record the outcome.

    Safe to call repeatedly (used for retry): it never creates messages.
    """
    if not email_enabled():
        return message  # notifications disabled: leave delivery records untouched

    if message.sender_type == M.SENDER_CENTRE:
        to_addr = admin_notification_email()
        missing_reason = "Admin notification email is not configured."
    else:
        to_addr = centre_email(message.ticket.centre)
        missing_reason = "No registered email found for this centre."

    message.email_attempts += 1
    message.email_to = to_addr
    if not to_addr:
        message.email_status = M.EMAIL_SKIPPED
        message.email_error = missing_reason
        message.save(update_fields=["email_status", "email_to", "email_error", "email_attempts"])
        return message

    try:
        subject, body = _build_email(message)
        EmailMessage(
            subject=subject,
            body=body,
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[to_addr],
        ).send(fail_silently=False)
    except Exception as exc:  # delivery problems must never lose the message
        logger.exception("Enquiry email failed for message %s", message.pk)
        message.email_status = M.EMAIL_FAILED
        message.email_error = f"{type(exc).__name__}: {exc}"[:1000]
    else:
        message.email_status = M.EMAIL_SENT
        message.email_error = ""
        message.email_sent_at = timezone.now()
    message.save(
        update_fields=["email_status", "email_to", "email_error", "email_attempts", "email_sent_at"]
    )
    return message


def retry_message_email(message):
    """Retry a failed/skipped delivery. No new conversation message is made."""
    if not email_enabled():
        return message
    if message.email_status not in (M.EMAIL_FAILED, M.EMAIL_SKIPPED):
        return message
    return send_message_email(message)


# ------------------------------------------------------------ operations
def create_ticket(centre, user, subject, category, body):
    with transaction.atomic():
        ticket = T.objects.create(
            centre=centre, subject=subject, category=category, status=T.STATUS_NEW
        )
        ticket.ticket_no = f"ENQ-{ticket.pk:06d}"
        ticket.save(update_fields=["ticket_no"])
        _record_status(ticket, T.STATUS_NEW, user, "Ticket created")
        message = M.objects.create(
            ticket=ticket, sender_type=M.SENDER_CENTRE, sender_user=user, body=body
        )
    send_message_email(message)  # after commit
    return ticket, message


def add_centre_reply(ticket, user, body):
    with transaction.atomic():
        ticket = T.objects.select_for_update().get(pk=ticket.pk)
        if ticket.is_closed:
            raise ValueError("This ticket is closed.")
        message = M.objects.create(
            ticket=ticket, sender_type=M.SENDER_CENTRE, sender_user=user, body=body
        )
        if ticket.status in (T.STATUS_WAITING, T.STATUS_RESOLVED):
            _record_status(ticket, T.STATUS_OPEN, user, "Centre replied")
            _touch(ticket, status=T.STATUS_OPEN, closed_at=None)
        else:
            _touch(ticket)
    send_message_email(message)
    return message


def add_admin_reply(ticket, user, body):
    with transaction.atomic():
        ticket = T.objects.select_for_update().get(pk=ticket.pk)
        if ticket.is_closed:
            raise ValueError("This ticket is closed.")
        message = M.objects.create(
            ticket=ticket, sender_type=M.SENDER_ADMIN, sender_user=user, body=body
        )
        if ticket.status in (T.STATUS_NEW, T.STATUS_OPEN, T.STATUS_IN_PROGRESS):
            _record_status(ticket, T.STATUS_WAITING, user, "Admin replied")
            _touch(ticket, status=T.STATUS_WAITING)
        else:
            _touch(ticket)
    send_message_email(message)
    return message


def change_status(ticket, user, new_status, note=""):
    valid = {k for k, _ in T.STATUS_CHOICES}
    if new_status not in valid:
        raise ValueError("Invalid status.")
    with transaction.atomic():
        ticket = T.objects.select_for_update().get(pk=ticket.pk)
        if ticket.status == new_status:
            return ticket
        _record_status(ticket, new_status, user, note[:200])
        closed_at = timezone.now() if new_status == T.STATUS_CLOSED else None
        _touch(ticket, status=new_status, closed_at=closed_at)
    return ticket
