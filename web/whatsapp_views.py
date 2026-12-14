from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from . import whatsapp_service as svc
from .forms import WhatsAppContactForm
from .models import AddState, WhatsAppContact, WhatsAppStateAssignment
from .views import AdminOrHeadOfficeRequiredMixin, KeralaRequiredMixin


# ------------------------------------------------------------------ admin
class WhatsAppContactListView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request):
        contacts = list(WhatsAppContact.objects.prefetch_related("assignments__state"))
        for c in contacts:
            c.status = svc.contact_status(c)
            c.state_names = sorted(a.state.state_name for a in c.assignments.all())
        return render(request, "web/whatsapp/contact_list.html", {
            "contacts": contacts,
            "missing": svc.states_without_active_contact(),
        })


def _state_rows(contact, checked_ids):
    owners = {
        a.active_state_id: a.contact
        for a in WhatsAppStateAssignment.objects.filter(active_state__isnull=False).select_related("contact")
        if not (contact and a.contact_id == contact.pk)
    }
    return [
        {"state": s, "checked": s.pk in checked_ids, "owner": owners.get(s.pk)}
        for s in AddState.objects.order_by("state_name")
    ]


class _ContactFormView(AdminOrHeadOfficeRequiredMixin, View):
    contact = None
    title = ""

    def render_form(self, request, form, checked_ids):
        return render(request, "web/whatsapp/contact_form.html", {
            "form": form, "contact": self.contact, "title": self.title,
            "state_rows": _state_rows(self.contact, checked_ids),
        })

    def post(self, request, *args, **kwargs):
        form = WhatsAppContactForm(request.POST)
        checked = {int(v) for v in request.POST.getlist("states") if v.isdigit()}
        if not form.is_valid():
            return self.render_form(request, form, checked)
        d = form.cleaned_data
        try:
            contact = svc.save_contact(
                self.contact, d["label"], d["whatsapp_number"], d["is_active"], d["states"]
            )
        except svc.AssignmentConflict as exc:
            for m in exc.messages:
                form.add_error(None, m)
            return self.render_form(request, form, checked)
        status = svc.contact_status(contact)
        if status == svc.STATUS_DRAFT:
            messages.warning(request, f'"{contact.label}" saved as Draft: no states assigned, so it is not available to centres.')
        else:
            messages.success(request, f'"{contact.label}" saved ({status}).')
        return redirect("web:whatsapp_list")


class WhatsAppContactCreateView(_ContactFormView):
    title = "Add WhatsApp Contact"

    def get(self, request):
        return self.render_form(request, WhatsAppContactForm(initial={"is_active": True}), set())


class WhatsAppContactUpdateView(_ContactFormView):
    title = "Edit WhatsApp Contact"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.usertype in ("Administrator", "HeadOffice"):
            self.contact = get_object_or_404(WhatsAppContact, pk=kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get(self, request, pk):
        ids = set(self.contact.assignments.values_list("state_id", flat=True))
        form = WhatsAppContactForm(initial={
            "label": self.contact.label, "whatsapp_number": self.contact.whatsapp_number,
            "is_active": self.contact.is_active,
        })
        return self.render_form(request, form, ids)


class WhatsAppContactToggleView(AdminOrHeadOfficeRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        contact = get_object_or_404(WhatsAppContact, pk=pk)
        activate = request.POST.get("action") == "activate"
        try:
            svc.set_contact_active(contact, activate)
        except svc.AssignmentConflict as exc:
            for m in exc.messages:
                messages.error(request, f"Cannot activate: {m}")
            return redirect("web:whatsapp_list")
        contact.refresh_from_db()
        if activate and svc.contact_status(contact) == svc.STATUS_DRAFT:
            messages.warning(request, f'"{contact.label}" has no states assigned, so it remains a Draft and is not available to centres.')
        else:
            messages.success(request, f'"{contact.label}" {"activated" if activate else "deactivated"}.')
        return redirect("web:whatsapp_list")


# ----------------------------------------------------------------- centre
class WhatsAppResolveView(KeralaRequiredMixin, View):
    """Return only the number for the logged-in centre's own state."""

    def get(self, request):
        number = svc.resolve_number_for_user(request.user)
        if number:
            data = {"available": True, "number": number}
        else:
            data = {"available": False, "message": svc.UNAVAILABLE_MESSAGE}
        response = JsonResponse(data)
        response["Cache-Control"] = "no-store"
        return response
