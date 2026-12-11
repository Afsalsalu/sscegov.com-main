"""Server-side verification of certificate payments.

A certificate is marked paid only through fulfil(), and only for a Razorpay
order this application created for that user, with a captured payment of the
expected amount and currency.

Online payment is off until CERTIFICATE_FEE_PAISE (setting or environment
variable) holds the fee in paise. RAZORPAY_WEBHOOK_SECRET enables the webhook.
"""

import json
import logging
import os

import razorpay
from django.conf import settings
from django.db import transaction
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from exam.models import MainExamProgress
from exam.models.user_registration import Certificate, TemporaryUser

from .constants import PaymentStatus
from .models import CentreUserAccount, CertificateOrder, CertificatePayment

logger = logging.getLogger(__name__)
CURRENCY = "INR"

SUCCESS, PENDING, FAILED = "success", "pending", "failed"
MESSAGES = {
    SUCCESS: "Payment successful. Your certificate is now available.",
    PENDING: "Payment is pending. Your certificate unlocks once Razorpay confirms it.",
    FAILED: "Payment could not be verified. Your certificate has not been unlocked.",
}


def _config(name):
    return getattr(settings, name, None) or os.getenv(name) or ""


def certificate_fee():
    """Fee in paise, or None when online payment is not configured."""
    value = str(_config("CERTIFICATE_FEE_PAISE"))
    return int(value) if value.isdigit() and int(value) >= 100 else None


def razorpay_client():
    return razorpay.Client(auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET))


def has_paid(user):
    return (
        CentreUserAccount.objects.filter(user=user, certificate_paid=True).exists()
        or TemporaryUser.objects.filter(user=user, certificate_paid=True).exists()
    )


def is_eligible(user):
    """Centres may buy a certificate; exam candidates only after passing the main exam."""
    return (
        CentreUserAccount.objects.filter(user=user).exists()
        or MainExamProgress.objects.filter(user=user, status="Passed").exists()
    )


def get_or_create_order(user):
    """The user's open order, creating one if needed. None if nothing is payable."""
    fee = certificate_fee()
    if fee is None or has_paid(user) or not is_eligible(user):
        return None
    order = (
        CertificateOrder.objects.filter(user=user, amount=fee, currency=CURRENCY, paid_at=None)
        .order_by("-created_at")
        .first()
    )
    if order:
        return order
    created = razorpay_client().order.create(
        data={"amount": fee, "currency": CURRENCY, "receipt": f"cert_{user.pk}", "payment_capture": 1}
    )
    return CertificateOrder.objects.create(
        user=user, order_id=created["id"], amount=fee, currency=CURRENCY
    )


def _check_payment(order, payment):
    if (
        payment.get("order_id") != order.order_id
        or payment.get("amount") != order.amount
        or payment.get("currency") != order.currency
    ):
        logger.warning("Certificate payment does not match order %s", order.order_id)
        return FAILED
    status = payment.get("status")
    if status == "captured":
        return SUCCESS
    return PENDING if status in ("created", "authorized") else FAILED


def fulfil(order, payment_id, signature=""):
    """Mark the order and the user's certificate paid, exactly once."""
    with transaction.atomic():
        order = CertificateOrder.objects.select_for_update().get(pk=order.pk)
        if order.paid_at:
            return SUCCESS if order.payment_id == payment_id else FAILED
        if CertificateOrder.objects.filter(payment_id=payment_id).exists():
            return FAILED
        order.payment_id = payment_id
        order.paid_at = timezone.now()
        order.save(update_fields=["payment_id", "paid_at"])

        for candidate in TemporaryUser.objects.filter(user=order.user):
            candidate.certificate_paid = True
            candidate.save(update_fields=["certificate_paid"])
            if not Certificate.objects.filter(user=candidate).exists():
                Certificate.objects.create(user=candidate, is_paid=True, time=timezone.now())

        centre = CentreUserAccount.objects.filter(user=order.user).first()
        if centre:
            centre.certificate_paid = True
            centre.save(update_fields=["certificate_paid"])
            CertificatePayment.objects.create(
                user_registration=centre,
                amount=order.amount / 100,
                status=PaymentStatus.SUCCESS,
                provider_order_id=order.order_id,
                payment_id=payment_id,
                signature_id=signature,
                is_certificate_payment=True,
            )
    return SUCCESS


def confirm_payment(user, order_id, payment_id, signature):
    """Verify what the browser reports after checkout. Returns a status string."""
    if not (order_id and payment_id and signature):
        return FAILED
    order = CertificateOrder.objects.filter(user=user, order_id=order_id).first()
    if not order:
        return FAILED
    client = razorpay_client()
    try:
        client.utility.verify_payment_signature(
            {
                "razorpay_order_id": order.order_id,
                "razorpay_payment_id": payment_id,
                "razorpay_signature": signature,
            }
        )
    except razorpay.errors.SignatureVerificationError:
        logger.warning("Bad certificate payment signature for order %s", order.order_id)
        return FAILED
    try:
        payment = client.payment.fetch(payment_id)
    except Exception:
        logger.exception("Could not fetch certificate payment for order %s", order.order_id)
        return PENDING
    result = _check_payment(order, payment)
    return fulfil(order, payment_id, signature) if result == SUCCESS else result


def payment_response(status, http_status=None):
    return JsonResponse(
        {"status": status, "success": status == SUCCESS, "message": MESSAGES[status]},
        status=http_status or (400 if status == FAILED else 200),
    )


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    secret = _config("RAZORPAY_WEBHOOK_SECRET")
    if not secret:
        return JsonResponse({"error": "Webhook is not configured."}, status=503)
    try:
        body = request.body.decode("utf-8")
        razorpay_client().utility.verify_webhook_signature(
            body, request.headers.get("X-Razorpay-Signature", ""), secret
        )
        event = json.loads(body)
    except (razorpay.errors.SignatureVerificationError, UnicodeDecodeError, ValueError, TypeError):
        return JsonResponse({"error": "Invalid signature or body."}, status=400)

    if event.get("event") in ("payment.captured", "order.paid"):
        payment = event.get("payload", {}).get("payment", {}).get("entity", {})
        order = CertificateOrder.objects.filter(order_id=payment.get("order_id") or "").first()
        # Orders for other products are acknowledged and ignored.
        if order and payment.get("id") and _check_payment(order, payment) == SUCCESS:
            fulfil(order, payment["id"])
    return JsonResponse({"status": "ok"})
