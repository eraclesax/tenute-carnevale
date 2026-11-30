from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import Order, Product
from .notifications import notify_customer


def next_step(order):
    if order.status == Order.Status.RECEIVED:
        return "confirm_payment" if order.accepted_at else "accept"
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
        pending = pending.filter(status=Order.Status.RECEIVED, accepted_at__isnull=False)
        fields = {"status": Order.Status.PROCESSING, "payment_confirmed_at": now}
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
