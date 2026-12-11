import logging
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import UUID

import stripe
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from .models import Order, StripeCheckoutDraft
from .notifications import notify_customer
from .order_workflow import restore_order_stock
from .stripe_drafts import apply_draft_event, release_missing_stripe_session
from .stripe_refunds import apply_refund_event

logger = logging.getLogger(__name__)
CHECKOUT_DURATION = timedelta(hours=1)
CHECKOUT_EVENTS = {"checkout.session.completed", "checkout.session.expired"}
REFUND_EVENTS = {"refund.created", "refund.updated", "refund.failed"}
EVENT_TYPES = CHECKOUT_EVENTS | REFUND_EVENTS


def stripe_configured():
    """Restituisce True se le chiavi Stripe sono impostate e l’URL pubblico è valido."""
    try:
        base = urlsplit(settings.STRIPE_PUBLIC_BASE_URL)
        hostname = base.hostname
        base.port  # Validate an explicitly configured port.
    except ValueError:
        return False
    return bool(
        settings.STRIPE_SECRET_KEY and settings.STRIPE_WEBHOOK_SECRET
        and hostname and not (base.username or base.password or base.query or base.fragment or base.path)
        and (base.scheme == "https" or (
            base.scheme == "http" and hostname in {"localhost", "127.0.0.1", "::1"}
        ))
    )


def eligible_orders():
    """Restituisce il queryset degli ordini ricevuti e accettati con scorte riservate."""
    return Order.objects.filter(
        status=Order.Status.RECEIVED, accepted_at__isnull=False, stock_reserved=True,
    )


def amount_in_cents(order):
    # Every current order is denominated in EUR, with a two-decimal total.
    """Converte il totale dell’ordine in centesimi e restituisce un intero."""
    return int(order.total * 100)


def start_checkout(order):
    """Crea o recupera la sessione Stripe per l’ordine e restituisce l’URL di pagamento se aperta, altrimenti None."""
    now = timezone.now()
    eligible = eligible_orders().filter(pk=order.pk)
    eligible.filter(payment_method="", quoted_payment_method__in=("", "stripe")).update(
        payment_method="stripe", stripe_started_at=now,
    )
    order = eligible.filter(payment_method="stripe").first()
    if order is None:
        return None

    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    if order.stripe_session_id:
        checkout = sessions.retrieve(order.stripe_session_id)
    else:
        expires_at = order.stripe_started_at + CHECKOUT_DURATION
        if now >= expires_at:
            return None
        checkout = create_checkout_session(
            sessions, order, amount_in_cents(order), expires_at, "tenute_order_reference", "tenute-order",
        )
        attached = eligible.filter(payment_method="stripe", stripe_session_id__isnull=True).update(
            stripe_session_id=checkout.id,
        )
        if not attached and not eligible.filter(payment_method="stripe", stripe_session_id=checkout.id).exists():
            return None

    if checkout.status == "open" and checkout.url:
        return checkout.url
    return None


def create_checkout_session(sessions, record, amount_cents, expires_at, metadata_key, key_prefix):
    """Crea una sessione Stripe per i dati e l’importo fissati dal checkout."""
    reference = str(record.reference)
    with override(record.language):
        success_url = settings.STRIPE_PUBLIC_BASE_URL + reverse("shop:payment_complete")
        cancel_url = settings.STRIPE_PUBLIC_BASE_URL + reverse("shop:payment_incomplete")
    return sessions.create({
        "mode": "payment",
        "payment_method_types": ["card"],
        "adaptive_pricing": {"enabled": False},
        "client_reference_id": reference,
        "metadata": {metadata_key: reference},
        **({"customer_email": record.email} if record.email else {}),
        "success_url": success_url,
        "cancel_url": cancel_url,
        "expires_at": int(expires_at.timestamp()),
        "line_items": [{
            "quantity": 1,
            "price_data": {
                "currency": record.currency.lower(),
                "unit_amount": amount_cents,
                "product_data": {"name": f"Tenute Carnevale · {reference}"},
            },
        }],
    }, options={"idempotency_key": f"{key_prefix}-{reference}"})


def start_draft_checkout(draft):
    """Apre o riprende la sessione Stripe idempotente di una bozza ancora attiva."""
    if draft.closed_at:
        return None
    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    if draft.stripe_session_id:
        checkout = sessions.retrieve(draft.stripe_session_id)
    else:
        expires_at = draft.created_at + CHECKOUT_DURATION
        # Stripe richiede almeno 30 minuti di validità per una nuova sessione.
        if expires_at <= timezone.now() + timedelta(minutes=30):
            return None
        values = draft.snapshot["order"]
        record = Order(reference=draft.reference, language=values["language"], email=values["email"])
        checkout = create_checkout_session(
            sessions, record, draft.amount_cents, expires_at, "tenute_checkout_reference", "tenute-checkout",
        )
        StripeCheckoutDraft.objects.filter(pk=draft.pk, stripe_session_id__isnull=True).update(stripe_session_id=checkout.id)
    if checkout.status in {"complete", "expired"}:
        reconcile_draft_session(checkout)
    return checkout.url if checkout.status == "open" else None


def reconcile_draft_session(session):
    """Applica l’esito di una sessione verificata direttamente con Stripe."""
    event = "checkout.session.completed" if session.status == "complete" else "checkout.session.expired"
    apply_checkout_event(event, session.to_dict())


def reconcile_draft_return(draft):
    """Controlla presso Stripe l’esito della bozza se il webhook è ancora in transito."""
    if not draft.stripe_session_id or not settings.STRIPE_SECRET_KEY:
        return
    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    try:
        session = sessions.retrieve(draft.stripe_session_id)
    except stripe.StripeError as exc:
        logger.warning("Verifica bozza Stripe %s rimandata (%s).", draft.reference, type(exc).__name__)
        return
    if session.status in {"complete", "expired"}:
        reconcile_draft_session(session)


def reconcile_stale_draft(draft):
    """Controlla una bozza scaduta, anche se la creazione remota era rimasta senza risposta."""
    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    if draft.stripe_session_id:
        session = sessions.retrieve(draft.stripe_session_id)
    else:
        matches = sessions.list({"created": {
            "gte": int(draft.created_at.timestamp()),
            "lte": int((draft.created_at + CHECKOUT_DURATION).timestamp()),
        }})
        session = next(
            (item for item in matches.auto_paging_iter()
             if item.metadata.get("tenute_checkout_reference") == str(draft.reference)),
            None,
        )
        if session is None:
            release_missing_stripe_session(draft.reference)
            return
    if session.status in {"complete", "expired"}:
        reconcile_draft_session(session)


def cancel_draft_checkout(draft):
    """Chiude la sessione aperta su richiesta del cliente e applica lo stato verificato."""
    if not draft.stripe_session_id:
        return
    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    session = sessions.retrieve(draft.stripe_session_id)
    if session.status == "open":
        try:
            session = sessions.expire(draft.stripe_session_id)
        except stripe.InvalidRequestError:
            session = sessions.retrieve(draft.stripe_session_id)
    if session.status in {"complete", "expired"}:
        reconcile_draft_session(session)


def reconcile_checkout_return(order):
    """Verifica presso Stripe la sessione salvata e applica un eventuale esito definitivo."""
    if order.payment_method != "stripe" or not order.stripe_session_id or not settings.STRIPE_SECRET_KEY:
        return

    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    try:
        session = sessions.retrieve(order.stripe_session_id)
    except stripe.StripeError as exc:
        logger.warning("Verifica del ritorno Stripe rimandata per l’ordine %s (%s).", order.reference, type(exc).__name__)
        return
    if session.status in {"complete", "expired"}:
        event = "checkout.session.completed" if session.status == "complete" else "checkout.session.expired"
        apply_checkout_event(event, session.to_dict())


def expire_unpaid_checkout(order):
    """Chiude la sessione Stripe dell’ordine se aperta e indica se il checkout consente l’annullamento."""
    if order.status != Order.Status.RECEIVED or order.payment_method != "stripe" or order.payment_confirmed_at:
        return True
    if not order.stripe_session_id or not settings.STRIPE_SECRET_KEY:
        return False

    sessions = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2).v1.checkout.sessions
    checkout = sessions.retrieve(order.stripe_session_id)
    if checkout.status == "open":
        try:
            checkout = sessions.expire(order.stripe_session_id)
        except stripe.InvalidRequestError:
            # Another request may already have closed the session.
            checkout = sessions.retrieve(order.stripe_session_id)
    return checkout.status == "expired" and checkout.payment_status == "unpaid"


@transaction.atomic
def apply_checkout_event(event_type, session):
    """Applica all’ordine l’esito di pagamento o scadenza dalla sessione e dal tipo di evento Stripe verificato."""
    metadata = session.get("metadata") or {}
    reference = metadata.get("tenute_checkout_reference") or metadata.get("tenute_order_reference")
    if not reference:
        return
    try:
        reference = UUID(reference)
    except (ValueError, AttributeError, TypeError):
        return

    if metadata.get("tenute_checkout_reference"):
        apply_draft_event(reference, event_type, session)
        return

    order = Order.objects.filter(reference=reference, payment_method="stripe").first()
    if order is None:
        return
    session_id = session.get("id")
    if (
        not session_id
        or session.get("mode") != "payment"
        or session.get("client_reference_id") != str(reference)
        or session.get("currency") != order.currency.lower()
        or session.get("amount_total") != amount_in_cents(order)
        or (order.stripe_session_id and order.stripe_session_id != session_id)
    ):
        logger.warning("Evento Stripe con dati discordanti per l’ordine %s.", reference)
        return

    pending = eligible_orders().filter(pk=order.pk, payment_method="stripe").filter(
        Q(stripe_session_id=session_id) | Q(stripe_session_id__isnull=True),
    )
    if event_type == "checkout.session.completed" and session.get("payment_status") == "paid" and session.get("status") == "complete":
        updated = pending.update(
            stripe_session_id=session_id, status=Order.Status.PROCESSING,
            payment_confirmed_at=timezone.now(), stock_reserved=False,
            stripe_payment_intent_id=session.get("payment_intent") or order.stripe_payment_intent_id,
        )
        if updated:
            order.refresh_from_db()
            notify_customer(order)
    elif event_type == "checkout.session.expired" and session.get("status") == "expired" and session.get("payment_status") == "unpaid":
        updated = pending.update(
            stripe_session_id=session_id, status=Order.Status.CANCELLED, stock_reserved=False,
        )
        if updated:
            restore_order_stock(order)


@csrf_exempt
@require_POST
def stripe_webhook(request):
    if not settings.STRIPE_WEBHOOK_SECRET:
        return HttpResponse(status=503)
    try:
        event = stripe.Webhook.construct_event(
            request.body, request.headers.get("Stripe-Signature", ""), settings.STRIPE_WEBHOOK_SECRET,
        )
    except (ValueError, stripe.SignatureVerificationError):
        return HttpResponse(status=400)

    if event["type"] in EVENT_TYPES:
        key = settings.STRIPE_SECRET_KEY
        is_live = event["livemode"]
        if (key.startswith(("sk_test_", "rk_test_")) and is_live) or (
            key.startswith(("sk_live_", "rk_live_")) and not is_live
        ):
            return HttpResponse(status=400)
        resource = event["data"]["object"].to_dict()
        if event["type"] in REFUND_EVENTS:
            try:
                apply_refund_event(resource, event["created"])
            except stripe.StripeError as exc:
                logger.warning("Riconciliazione rimborso Stripe rimandata (%s).", type(exc).__name__)
                return HttpResponse(status=503)
        else:
            apply_checkout_event(event["type"], resource)
    return HttpResponse(status=200)
