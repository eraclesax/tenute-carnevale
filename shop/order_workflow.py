from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Order, Product
from .notifications import notify_customer


def next_step(order):
    if order.status == Order.Status.RECEIVED:
        if not order.accepted_at:
            return "accept"
        return "confirm_payment" if order.payment_method != "stripe" else None
    if order.status == Order.Status.PROCESSING:
        return "ship"
    return None


@transaction.atomic
def advance_order(order, step, *, notify, tracking_number=""):
    now = timezone.now()
    pending = Order.objects.filter(pk=order.pk)
    if step == "accept":
        pending = pending.filter(status=Order.Status.RECEIVED, accepted_at__isnull=True)
        fields = {"accepted_at": now}
    elif step == "confirm_payment":
        pending = pending.filter(status=Order.Status.RECEIVED, accepted_at__isnull=False).exclude(payment_method="stripe")
        fields = {"status": Order.Status.PROCESSING, "payment_confirmed_at": now, "stock_reserved": False}
    elif step == "ship":
        pending = pending.filter(status=Order.Status.PROCESSING)
        fields = {"status": Order.Status.SHIPPED, "shipped_at": now, "tracking_number": tracking_number}
    else:
        return False
    if not pending.update(**fields):
        return False
    if notify:
        order.refresh_from_db()
        notify_customer(order)
    return True


class OrderStockChanged(Exception):
    pass


def deduct_order_stock(lines):
    # Update in a consistent order when two checkouts compete for overlapping stock.
    for line in sorted(lines, key=lambda line: line["product"].pk):
        item = line["product"]
        quantity = line["quantity"]
        updated = Product.objects.filter(
            pk=item.pk, active=True, available=True, stock_quantity__gte=quantity,
            price=item.price, shipping_weight_kg=item.shipping_weight_kg,
        ).update(stock_quantity=F("stock_quantity") - quantity)
        if not updated:
            raise OrderStockChanged


def restore_order_stock(order):
    for line in order.lines.exclude(product_id=None).order_by("product_id"):
        Product.objects.filter(pk=line.product_id).update(
            stock_quantity=F("stock_quantity") + line.quantity,
        )


@transaction.atomic
def cancel_order(order, *, reason, notify):
    if order.status == Order.Status.DELETED:
        return False
    cancelled = Order.objects.filter(
        pk=order.pk, status=order.status, payment_method=order.payment_method,
    ).update(
        status=Order.Status.DELETED, cancellation_reason=reason, stock_reserved=False,
    )
    if not cancelled:
        return False
    if order.status != Order.Status.CANCELLED:
        restore_order_stock(order)
    if notify:
        order.refresh_from_db()
        notify_customer(order)
    return True
