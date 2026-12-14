"""WhatsApp contact management: number rules, state assignment, resolution.

All writes to contacts / state assignments go through this module so that
`WhatsAppStateAssignment.active_state` always mirrors the contact's active flag.
Messages typed by centres never reach the server (the browser builds the wa.me URL).
"""
import re
from collections import Counter
from types import SimpleNamespace

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .download_forms import state_for_user
from .models import (
    AddState,
    CentreUserAccount,
    WhatsAppContact,
    WhatsAppStateAssignment,
)

DEFAULT_COUNTRY_CODE = "91"
MAX_MESSAGE_LENGTH = 1000
UNAVAILABLE_MESSAGE = "WhatsApp support is not available for your state yet."

STATUS_DRAFT, STATUS_ACTIVE, STATUS_INACTIVE = "Draft", "Active", "Inactive"


class AssignmentConflict(Exception):
    """A state is already owned by another active contact."""

    def __init__(self, conflicts=None, message=None):
        self.conflicts = conflicts or []  # [(AddState, WhatsAppContact)]
        self.messages = (
            [f'{s.state_name} is already assigned to "{c.label}".' for s, c in self.conflicts]
            or [message or "A state was just assigned to another contact. Please retry."]
        )
        super().__init__(" ".join(self.messages))


# ------------------------------------------------------------------ numbers
_ALLOWED = re.compile(r"^[\d\s\-\+\(\)\.]+$")


def normalize_number(raw):
    """Return digits incl. country code, or raise ValidationError."""
    text = (raw or "").strip()
    if not text or not _ALLOWED.match(text):
        raise ValidationError("Enter a valid WhatsApp number, e.g. 9876543210 or +91 98765 43210.")
    digits = re.sub(r"\D", "", text)
    if not text.startswith("+") and digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 10 and digits[0] in "6789":
        digits = DEFAULT_COUNTRY_CODE + digits
    if not (8 <= len(digits) <= 15) or digits.startswith("0"):
        raise ValidationError("Enter a valid WhatsApp number (8-15 digits with country code, or a 10-digit Indian mobile).")
    return digits


# ------------------------------------------------------------------- status
def contact_status(contact):
    if not contact.is_active:
        return STATUS_INACTIVE
    return STATUS_ACTIVE if len(contact.assignments.all()) else STATUS_DRAFT


# -------------------------------------------------------------- assignments
def _conflicts(states, exclude_contact=None):
    qs = WhatsAppStateAssignment.objects.filter(active_state__in=states).select_related("contact", "active_state")
    if exclude_contact is not None and exclude_contact.pk:
        qs = qs.exclude(contact=exclude_contact)
    return [(a.active_state, a.contact) for a in qs]


def save_contact(contact, label, number, is_active, states):
    """Create or update a contact and its state assignments atomically.

    `number` must already be normalised. Raises AssignmentConflict when an
    active contact would share a state with another active contact.
    """
    states = list(states)
    try:
        with transaction.atomic():
            if is_active:
                found = _conflicts(states, exclude_contact=contact)
                if found:
                    raise AssignmentConflict(found)
            if contact is None:
                contact = WhatsAppContact(label=label, whatsapp_number=number, is_active=is_active)
            else:
                contact = WhatsAppContact.objects.select_for_update().get(pk=contact.pk)
                contact.label, contact.whatsapp_number, contact.is_active = label, number, is_active
            contact.save()
            wanted = {s.pk: s for s in states}
            existing = {a.state_id: a for a in contact.assignments.all()}
            for state_id, assignment in existing.items():
                if state_id not in wanted:
                    assignment.delete()
            for state_id, state in wanted.items():
                active_state = state if is_active else None
                if state_id in existing:
                    a = existing[state_id]
                    if a.active_state_id != (active_state.pk if active_state else None):
                        a.active_state = active_state
                        a.save(update_fields=["active_state"])
                else:
                    WhatsAppStateAssignment.objects.create(contact=contact, state=state, active_state=active_state)
    except IntegrityError:
        # Another request claimed a state between our check and our write.
        raise AssignmentConflict(message="A state was just assigned to another active contact. Please review and retry.")
    return contact


def set_contact_active(contact, active):
    """Activate / deactivate. Activation validates every assigned state first."""
    try:
        with transaction.atomic():
            contact = WhatsAppContact.objects.select_for_update().get(pk=contact.pk)
            assignments = list(contact.assignments.select_related("state"))
            if active:
                found = _conflicts([a.state for a in assignments], exclude_contact=contact)
                if found:
                    raise AssignmentConflict(found)
            contact.is_active = active
            contact.save(update_fields=["is_active", "updated_at"])
            for a in assignments:
                a.active_state = a.state if active else None
                a.save(update_fields=["active_state"])
    except IntegrityError:
        raise AssignmentConflict(message="A state was just assigned to another active contact. Please review and retry.")
    return contact


# --------------------------------------------------------------- resolution
def resolve_number_for_user(user):
    """The active contact number for the user's own state, else None."""
    state = state_for_user(user)  # existing normalised AddState matching
    if state is None:
        return None
    a = (
        WhatsAppStateAssignment.objects.filter(active_state=state, contact__is_active=True)
        .select_related("contact")
        .first()
    )
    return a.contact.whatsapp_number if a else None


def states_without_active_contact():
    """[(AddState, centre_count)] for states that have centres but no active contact."""
    per_state = Counter()
    raw_counts = (
        CentreUserAccount.objects.exclude(state="").values_list("state")
    )
    for raw, n in Counter(v[0] for v in raw_counts).items():
        # Reuse state_for_user() so matching is identical to the centre side.
        fake_user = SimpleNamespace(centre=SimpleNamespace(state=raw))
        state = state_for_user(fake_user)
        if state is not None:
            per_state[state.pk] += n
    covered = set(
        WhatsAppStateAssignment.objects.filter(active_state__isnull=False, contact__is_active=True)
        .values_list("active_state_id", flat=True)
    )
    states = {s.pk: s for s in AddState.objects.filter(pk__in=per_state)}
    rows = [(states[pk], n) for pk, n in per_state.items() if pk not in covered and pk in states]
    rows.sort(key=lambda r: r[0].state_name.lower())
    return rows
