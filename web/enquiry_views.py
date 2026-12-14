from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from . import enquiry_service as svc
from .forms import (
    EnquiryReplyForm,
    EnquirySettingsForm,
    EnquiryStatusForm,
    EnquiryTicketForm,
)
from .models import EnquiryMessage, EnquirySettings, EnquiryTicket
from .views import AdminOrHeadOfficeRequiredMixin, KeralaRequiredMixin


# ----------------------------------------------------------------- centre
class CentreEnquiryMixin(KeralaRequiredMixin):
    """Only usertype='centre' users that have a centre profile."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.usertype == "centre":
            self.centre = svc.centre_for_user(request.user)
            if self.centre is None:
                messages.error(request, "Your centre profile was not found.")
                return redirect("web:not_found")
        return super().dispatch(request, *args, **kwargs)

    def get_ticket(self, pk):
        # Ownership enforced in the query: other centres' tickets are 404.
        return get_object_or_404(EnquiryTicket, pk=pk, centre=self.centre)


class EnquiryNewView(CentreEnquiryMixin, View):
    template_name = "web/enquiry/centre_new.html"

    def get(self, request):
        return render(request, self.template_name, {"form": EnquiryTicketForm()})

    def post(self, request):
        form = EnquiryTicketForm(request.POST)
        if not form.is_valid():
            return render(request, self.template_name, {"form": form})
        d = form.cleaned_data
        ticket, message = svc.create_ticket(
            self.centre, request.user, d["subject"], d["category"], d["message"]
        )
        messages.success(request, f"Your enquiry {ticket.ticket_no} has been submitted.")
        return redirect("web:enquiry_thread", pk=ticket.pk)


class EnquiryMyTicketsView(CentreEnquiryMixin, View):
    def get(self, request):
        qs = EnquiryTicket.objects.filter(centre=self.centre)
        status = request.GET.get("status", "")
        if status in dict(EnquiryTicket.STATUS_CHOICES):
            qs = qs.filter(status=status)
        page = Paginator(qs, 15).get_page(request.GET.get("page"))
        return render(request, "web/enquiry/centre_list.html", {
            "page": page, "status": status, "statuses": EnquiryTicket.STATUS_CHOICES,
        })


class EnquiryThreadView(CentreEnquiryMixin, View):
    def _render(self, request, ticket, form):
        return render(request, "web/enquiry/centre_thread.html", {
            "ticket": ticket,
            "conversation": ticket.messages.select_related("sender_user"),
            "form": form,
        })

    def get(self, request, pk):
        return self._render(request, self.get_ticket(pk), EnquiryReplyForm())

    def post(self, request, pk):
        ticket = self.get_ticket(pk)
        if ticket.is_closed:
            messages.error(request, "This ticket is closed and cannot receive replies.")
            return redirect("web:enquiry_thread", pk=ticket.pk)
        form = EnquiryReplyForm(request.POST)
        if not form.is_valid():
            return self._render(request, ticket, form)
        svc.add_centre_reply(ticket, request.user, form.cleaned_data["body"])
        messages.success(request, "Your reply has been sent.")
        return redirect("web:enquiry_thread", pk=ticket.pk)


# ------------------------------------------------------------------ admin
class EnquiryAdminListView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request):
        qs = EnquiryTicket.objects.select_related("centre")
        status = request.GET.get("status", "")
        q = request.GET.get("q", "").strip()
        if status in dict(EnquiryTicket.STATUS_CHOICES):
            qs = qs.filter(status=status)
        if q:
            qs = qs.filter(
                Q(ticket_no__icontains=q) | Q(subject__icontains=q)
                | Q(centre__centre_name__icontains=q) | Q(centre__name__icontains=q)
            )
        page = Paginator(qs, 20).get_page(request.GET.get("page"))
        problem_ids = set() if not svc.email_enabled() else set(
            EnquiryMessage.objects.filter(
                ticket__in=[t.pk for t in page],
                email_status__in=[EnquiryMessage.EMAIL_FAILED, EnquiryMessage.EMAIL_SKIPPED],
            ).values_list("ticket_id", flat=True)
        )
        return render(request, "web/enquiry/admin_list.html", {
            "page": page, "status": status, "q": q,
            "statuses": EnquiryTicket.STATUS_CHOICES,
            "problem_ids": problem_ids,
            "notify_email": svc.admin_notification_email(),
            "email_enabled": svc.email_enabled(),
        })


class EnquiryAdminDetailView(AdminOrHeadOfficeRequiredMixin, View):
    def _render(self, request, ticket, reply_form=None):
        return render(request, "web/enquiry/admin_detail.html", {
            "ticket": ticket,
            "conversation": ticket.messages.select_related("sender_user"),
            "history": ticket.status_history.select_related("changed_by"),
            "reply_form": reply_form or EnquiryReplyForm(),
            "statuses": EnquiryTicket.STATUS_CHOICES,
            "centre_email": svc.centre_email(ticket.centre),
            "notify_email": svc.admin_notification_email(),
            "email_enabled": svc.email_enabled(),
        })

    def get(self, request, pk):
        ticket = get_object_or_404(EnquiryTicket.objects.select_related("centre"), pk=pk)
        return self._render(request, ticket)

    def post(self, request, pk):
        ticket = get_object_or_404(EnquiryTicket.objects.select_related("centre"), pk=pk)
        action = request.POST.get("action")
        if action == "status":
            form = EnquiryStatusForm(request.POST)
            if form.is_valid():
                svc.change_status(ticket, request.user, form.cleaned_data["status"], form.cleaned_data["note"])
                messages.success(request, "Status updated.")
            else:
                messages.error(request, "Invalid status.")
            return redirect("web:enquiry_admin_detail", pk=pk)
        form = EnquiryReplyForm(request.POST)
        if ticket.is_closed:
            messages.error(request, "This ticket is closed. Change its status to reply.")
            return redirect("web:enquiry_admin_detail", pk=pk)
        if not form.is_valid():
            return self._render(request, ticket, form)
        msg = svc.add_admin_reply(ticket, request.user, form.cleaned_data["body"])
        if not svc.email_enabled():
            messages.success(request, "Reply sent.")
        elif msg.email_status == EnquiryMessage.EMAIL_SENT:
            messages.success(request, "Reply sent and emailed to the centre.")
        else:
            messages.warning(
                request,
                "Reply saved, but the email was not delivered "
                f"({msg.get_email_status_display()}: {msg.email_error}). You can retry below.",
            )
        return redirect("web:enquiry_admin_detail", pk=pk)


class EnquiryRetryEmailView(AdminOrHeadOfficeRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk, msg_id):
        message = get_object_or_404(EnquiryMessage, pk=msg_id, ticket_id=pk)
        if not svc.email_enabled():
            messages.info(request, "Email notifications are currently disabled.")
            return redirect("web:enquiry_admin_detail", pk=pk)
        before = message.email_status
        svc.retry_message_email(message)
        if message.email_status == EnquiryMessage.EMAIL_SENT:
            messages.success(request, "Email delivered.")
        else:
            messages.error(request, f"Email still not delivered: {message.email_error}")
        return redirect("web:enquiry_admin_detail", pk=pk)


class EnquirySettingsView(AdminOrHeadOfficeRequiredMixin, View):
    def get(self, request):
        s = EnquirySettings.load()
        form = EnquirySettingsForm(initial={"admin_notification_email": s.admin_notification_email})
        return render(request, "web/enquiry/admin_settings.html", {"form": form, "settings_obj": s, "email_enabled": svc.email_enabled()})

    def post(self, request):
        s = EnquirySettings.load()
        form = EnquirySettingsForm(request.POST)
        if form.is_valid():
            s.admin_notification_email = form.cleaned_data["admin_notification_email"].strip()
            s.updated_by = request.user
            s.save()
            messages.success(request, "Enquiry settings saved.")
            return redirect("web:enquiry_settings")
        return render(request, "web/enquiry/admin_settings.html", {"form": form, "settings_obj": s})
