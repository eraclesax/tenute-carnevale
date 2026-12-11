import logging
from uuid import UUID

import stripe
from django.conf import settings
from django.db import transaction

from .models import Order, StripeRefund
from .stripe_drafts import apply_draft_event

logger = logging.getLogger(__name__)

STATUS_PRIORITY = {"pending": 0, "requires_action": 0, "succeeded": 1, "failed": 2, "canceled": 2}


def find_refunded_order(intent):
    """Cerca l’ordine dal PaymentIntent Stripe, anche tramite la sessione Checkout. Restituisce l’ordine o None."""
    orders = Order.objects.filter(payment_method="stripe")
    order = orders.filter(stripe_payment_intent_id=intent).first()
    if order is not None:
        return order

    # Older orders only stored the Checkout Session ID.
    client = stripe.StripeClient(settings.STRIPE_SECRET_KEY, max_network_retries=2)
    sessions = client.v1.checkout.sessions.list({"payment_intent": intent})
    sessions = list(sessions.auto_paging_iter())
    session_ids = [session.id for session in sessions]
    order = orders.filter(stripe_session_id__in=session_ids, stripe_payment_intent_id__isnull=True).first()
    if order is None:
        # Un rimborso può arrivare prima dell’evento di completamento del checkout.
        for session in sessions:
            reference = (getattr(session, "metadata", None) or {}).get("tenute_checkout_reference")
            if not reference or session.status != "complete" or session.payment_status != "paid":
                continue
            try:
                reference = UUID(reference)
            except (ValueError, AttributeError, TypeError):
                continue
            apply_draft_event(reference, "checkout.session.completed", session.to_dict())
        order = orders.filter(stripe_payment_intent_id=intent).first()
    if order is not None:
        orders.filter(pk=order.pk, stripe_payment_intent_id__isnull=True).update(stripe_payment_intent_id=intent)
    return order


def apply_refund_event(refund, event_created):
    """Registra o aggiorna il rimborso Stripe usando i dati ricevuti e il timestamp dell’evento."""
    intent = refund.get("payment_intent")
    status = refund.get("status")
    amount = refund.get("amount")
    refund_id = refund.get("id")
    if not intent or not refund_id or status not in STATUS_PRIORITY or not isinstance(amount, int) or amount <= 0:
        return

    order = find_refunded_order(intent)
    if order is None:
        return
    if refund.get("currency") != order.currency.lower() or amount > order.total * 100:
        logger.warning("Rimborso Stripe con importo o valuta discordanti per l’ordine %s.", order.reference)
        return

    with transaction.atomic():
        entry, created = StripeRefund.objects.select_for_update().get_or_create(
            stripe_id=refund_id,
            defaults={"order": order, "status": status, "amount_cents": amount, "event_created": event_created},
        )
        if created or entry.order_id != order.pk:
            return

        # Un webhook in ritardo non deve sovrascrivere uno stato più recente.
        previous = (entry.event_created, STATUS_PRIORITY[entry.status])
        updated = (event_created, STATUS_PRIORITY[status])
        if updated > previous:
            entry.status = status
            entry.event_created = event_created
            entry.amount_cents = amount
            entry.save(update_fields=["status", "event_created", "amount_cents"])
