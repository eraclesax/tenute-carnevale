import logging

from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone

from accounts.address_book import save_order_address
from accounts.order_linking import link_guest_order
from product_packaging.models import Confezione
from promotions.models import Coupon, CouponUse
from promotions.services import choose_promotions

from .ecoparcel_drafts import discard_alternative_drafts
from .models import EcoparcelDraft, Order, OrderLine, OrderPackage, Product, StripeCheckoutDraft
from .notifications import notify_customer, notify_store
from .order_workflow import OrderStockChanged, deduct_order_stock, reserve_order_packages

logger = logging.getLogger(__name__)


@transaction.atomic
def reserve_stripe_checkout(reference, defaults, line_values, packing, lines, *, user, rate, offers, coupon_code, save_address):
    """Riserva scorte, coupon e spedizione e conserva i dati necessari per creare l’ordine pagato."""
    order = Order(reference=reference, **defaults)
    draft, created = StripeCheckoutDraft.objects.get_or_create(reference=reference, defaults={
        "user": user if user.is_authenticated else None,
        "amount_cents": int(order.total * 100),
        "cart_quantities": {str(line["product_id"]): line["quantity"] for line in line_values},
    })
    if not created:
        return draft
    current = choose_promotions(lines, user, coupon_code, lock_coupon=True)
    if tuple(offer.signature for offer in current) != tuple(offer.signature for offer in offers):
        raise OrderStockChanged
    draft.coupon = next((offer.coupon for offer in current if offer.coupon), None)
    if rate.draft_id:
        if not EcoparcelDraft.objects.filter(
            pk=rate.draft_id, retained=False, amount=rate.amount, fingerprint=rate.draft_fingerprint,
        ).filter(
            Q(delivery_point__id=rate.delivery_point_id) if rate.points else Q(),
        ).update(retained=True):
            raise OrderStockChanged
        draft.shipping_draft_id = rate.draft_id
    deduct_order_stock(lines)
    draft.snapshot = {
        "order": {key: value for key, value in defaults.items() if key not in {"user", "accepted_at"}},
        "lines": line_values,
        "packages": reserve_order_packages(packing, lines),
        "auto_accept": defaults["accepted_at"] is not None,
        "save_address": save_address,
    }
    draft.save(update_fields=("coupon", "shipping_draft", "snapshot"))
    transaction.on_commit(lambda: discard_alternative_drafts(reference), robust=True)
    return draft


@transaction.atomic
def apply_draft_event(reference, event_type, session):
    """Trasforma una bozza pagata in ordine oppure libera la prenotazione scaduta."""
    draft = StripeCheckoutDraft.objects.select_for_update().filter(pk=reference, closed_at__isnull=True).first()
    if draft is None:
        return
    session_id = session.get("id")
    if (
        not session_id or session.get("mode") != "payment" or session.get("currency") != "eur"
        or session.get("client_reference_id") != str(reference) or session.get("amount_total") != draft.amount_cents
        or (draft.stripe_session_id and draft.stripe_session_id != session_id)
    ):
        logger.warning("Evento Stripe con dati discordanti per la bozza %s.", reference)
        return
    paid = event_type == "checkout.session.completed" and session.get("status") == "complete" and session.get("payment_status") == "paid"
    expired = event_type == "checkout.session.expired" and session.get("status") == "expired" and session.get("payment_status") == "unpaid"
    if not (paid or expired):
        return
    if draft.coupon_id:
        Coupon.objects.select_for_update().get(pk=draft.coupon_id)
    draft.stripe_session_id = session_id
    draft.closed_at = timezone.now()
    if paid:
        finalize_paid_draft(draft, session.get("payment_intent"))
    else:
        release_draft_stock(draft)
    draft.snapshot = {}
    draft.coupon = None
    draft.save(update_fields=("stripe_session_id", "order", "closed_at", "snapshot", "coupon"))


def finalize_paid_draft(draft, payment_intent):
    """Materializza l’ordine con i dati riservati e pianifica le notifiche."""
    snapshot = draft.snapshot
    accepted = draft.closed_at if snapshot["auto_accept"] else None
    values = {**snapshot["order"], "payment_method": "stripe", "stock_reserved": False}
    order = Order.objects.create(
        reference=draft.reference, user_id=draft.user_id, accepted_at=accepted,
        status=Order.Status.PROCESSING if accepted else Order.Status.RECEIVED,
        payment_confirmed_at=draft.closed_at, stripe_started_at=draft.created_at,
        stripe_session_id=draft.stripe_session_id, stripe_payment_intent_id=payment_intent or None,
        **values,
    )
    for model, stock_model, rows, key in (
        (OrderLine, Product, snapshot["lines"], "product_id"),
        (OrderPackage, Confezione, snapshot["packages"], "package_id"),
    ):
        existing = stock_model.objects.in_bulk(row[key] for row in rows)
        model.objects.bulk_create(
            model(order=order, **{**row, key: row[key] if row[key] in existing else None}) for row in rows
        )
    if draft.shipping_draft_id:
        EcoparcelDraft.objects.filter(pk=draft.shipping_draft_id).update(order=order)
    if draft.coupon_id:
        CouponUse.objects.create(order=order, coupon_id=draft.coupon_id)
    if draft.user_id and snapshot["save_address"]:
        save_order_address(draft.user, order)
    draft.order = order
    order.refresh_from_db()
    link_guest_order(order)
    notify_customer(order)
    notify_store(order)


def release_draft_stock(draft):
    """Reintegra scorte non pagate e sblocca la bozza di spedizione per la pulizia."""
    for pk, quantity in sorted(draft.cart_quantities.items(), key=lambda entry: int(entry[0])):
        Product.objects.filter(pk=pk).update(stock_quantity=F("stock_quantity") + quantity)
    for row in sorted(draft.snapshot["packages"], key=lambda row: row["package_id"]):
        Confezione.objects.filter(pk=row["package_id"]).update(stock_quantity=F("stock_quantity") + row["quantity"])
    if draft.shipping_draft_id:
        EcoparcelDraft.objects.filter(pk=draft.shipping_draft_id).update(retained=False)


@transaction.atomic
def release_missing_stripe_session(reference):
    """Libera una prenotazione scaduta dopo aver verificato che Stripe non abbia creato la sessione."""
    draft = StripeCheckoutDraft.objects.select_for_update().filter(
        pk=reference, closed_at__isnull=True, stripe_session_id__isnull=True,
    ).first()
    if draft:
        if draft.coupon_id:
            Coupon.objects.select_for_update().get(pk=draft.coupon_id)
        release_draft_stock(draft)
        draft.closed_at = timezone.now()
        draft.snapshot = {}
        draft.coupon = None
        draft.save(update_fields=("closed_at", "snapshot", "coupon"))
