"""Eligibility rules for Download Forms (state + service availability).

A form is available to a centre when BOTH hold:
  * state:   form.all_states, or the centre's state is in form.states
  * service: form.all_services, or one of the form's services has the same
             name as a service offered in the centre's state
Services are stored per state (StateService), so the same service in different
states is matched by (case-insensitive) name.
"""
import re

from django.db.models import Q

from .models import AddState, DownloadForm, StateService


def normalize_state(value):
    """'Andhra Pradesh', 'andhra-pradesh' and 'andhrapradesh' all compare equal."""
    value = (value or "").lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]", "", value)


def _norm_service(name):
    return (name or "").strip().lower()


def state_for_user(user):
    """The AddState master row for a centre user's own state, or None."""
    centre = getattr(user, "centre", None)
    if centre is None or not centre.state:
        return None
    wanted = normalize_state(centre.state)
    for state in AddState.objects.all():
        if normalize_state(state.state_name) == wanted or normalize_state(state.slug) == wanted:
            return state
    return None


def services_for_state(state):
    """Active services offered in a state (existing service-state relationship)."""
    if state is None:
        return StateService.objects.none()
    return StateService.objects.filter(state=state, is_active=True).order_by("service_name")


def _service_ids_by_name(names):
    wanted = {_norm_service(n) for n in names if n}
    if not wanted:
        return []
    return [
        pk
        for pk, name in StateService.objects.values_list("pk", "service_name")
        if _norm_service(name) in wanted
    ]


def forms_for_state(state, service_name=None):
    """Download forms a centre of `state` may see, optionally for one service."""
    state_q = Q(all_states=True)
    if state is not None:
        state_q |= Q(states=state)

    if service_name:
        names = [service_name]
    else:
        names = [s.service_name for s in services_for_state(state)]
    service_q = Q(all_services=True)
    ids = _service_ids_by_name(names)
    if ids:
        service_q |= Q(services__in=ids)

    return (
        DownloadForm.objects.filter(state_q & service_q)
        .distinct()
        .prefetch_related("states", "services")
        .order_by("-created_at", "-pk")
    )


def public_forms():
    """Visitors who are not signed-in centres only get unrestricted forms."""
    return DownloadForm.objects.filter(is_active=True, all_states=True, all_services=True)
