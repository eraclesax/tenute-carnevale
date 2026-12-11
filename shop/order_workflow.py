from django.db import transaction
from django.db.models import F
from django.utils import timezone

from product_packaging.models import Confezione

from .models import CASH_ON_DELIVERY_METHODS, Order, OrderPackage, Product
from .notifications import notify_customer


def next_step(order):
    """Restituisce il codice della prossima azione amministrativa per l’ordine, oppure None."""
    if order.status == Order.Status.RECEIVED:
        if not order.accepted_at:
            return "accept"
        if order.is_cash_on_delivery:
            return "prepare_cash_on_delivery"
        return "confirm_payment" if (order.payment_method or order.quoted_payment_method) != "stripe" else None
    if order.status == Order.Status.PROCESSING:
        return "ship"
    if order.status == Order.Status.SHIPPED and order.is_cash_on_delivery and not order.payment_confirmed_at:
        return "confirm_cash_on_delivery"
    return None


@transaction.atomic
def advance_order(order, step, *, notify, tracking_number=""):
    """Applica all’ordine il passaggio richiesto, con tracking e notifica se previsti. Restituisce True se applicato."""
    now = timezone.now()
    pending = Order.objects.filter(pk=order.pk)
    if step == "accept":
        pending = pending.filter(
            status=Order.Status.RECEIVED, accepted_at__isnull=True,
            payment_confirmed_at=order.payment_confirmed_at,
        )
        fields = {"accepted_at": now}
        if order.payment_confirmed_at:
            fields["status"] = Order.Status.PROCESSING
    elif step == "confirm_payment":
        pending = pending.filter(
            status=Order.Status.RECEIVED, accepted_at__isnull=False,
        ).exclude(payment_method__in=("stripe", *CASH_ON_DELIVERY_METHODS)).exclude(quoted_payment_method="stripe")
        fields = {"status": Order.Status.PROCESSING, "payment_confirmed_at": now, "stock_reserved": False}
    elif step == "prepare_cash_on_delivery":
        pending = pending.filter(
            status=Order.Status.RECEIVED, accepted_at__isnull=False, payment_method__in=CASH_ON_DELIVERY_METHODS,
        )
        fields = {"status": Order.Status.PROCESSING}
    elif step == "confirm_cash_on_delivery":
        pending = pending.filter(
            status=Order.Status.SHIPPED, payment_method__in=CASH_ON_DELIVERY_METHODS, payment_confirmed_at__isnull=True,
        )
        fields = {"payment_confirmed_at": now, "stock_reserved": False}
    elif step == "ship":
        pending = pending.filter(status=Order.Status.PROCESSING)
        fields = {"status": Order.Status.SHIPPED, "shipped_at": now, "tracking_number": tracking_number}
    else:
        return False
    if not pending.update(**fields):
        return False
    if notify:
        order.refresh_from_db()
        notify_customer(order, payment_received=step == "confirm_cash_on_delivery")
    return True


class OrderStockChanged(Exception):
    pass


def deduct_order_stock(lines):
    """Scala le quantità dalle righe del carrello nella transazione corrente. Solleva OrderStockChanged se una riga è cambiata."""
    # Update in a consistent order when two checkouts compete for overlapping stock.
    for line in sorted(lines, key=lambda line: line["product"].pk):
        item = line["product"]
        quantity = line["quantity"]
        updated = Product.objects.filter(
            pk=item.pk, active=True, available=True, stock_quantity__gte=quantity,
            price=item.price, shipping_weight_kg=item.shipping_weight_kg, vat_rate=item.vat_rate,
        ).update(stock_quantity=F("stock_quantity") - quantity)
        if not updated:
            raise OrderStockChanged


def deduct_order_packages(order, packing, lines):
    """Scala le confezioni e registra il contenuto per l’ordine. Solleva OrderStockChanged se il piano non è più valido."""
    OrderPackage.objects.bulk_create(
        OrderPackage(order=order, **values) for values in reserve_order_packages(packing, lines)
    )


def reserve_order_packages(packing, lines):
    """Scala le confezioni e restituisce i dati da salvare con l’ordine."""
    products = {line["product"].pk: line["product"] for line in lines}
    snapshots = []
    for group in sorted(packing, key=lambda group: group.package.pk):
        package = group.package
        updated = Confezione.objects.filter(
            pk=package.pk, disponibile=True, stock_quantity__gte=group.quantity,
            peso=package.peso, capacita=package.capacita, costo=package.costo,
            costo_riempitivo=package.costo_riempitivo, vat_rate=package.vat_rate,
            altezza=package.altezza, larghezza=package.larghezza, lunghezza=package.lunghezza,
        ).update(stock_quantity=F("stock_quantity") - group.quantity)
        if not updated or package.prodotti.filter(pk__in=group.contents).count() != len(group.contents):
            raise OrderStockChanged
        snapshots.append(dict(
            package_id=package.pk, name=package.nome, quantity=group.quantity,
            empty_slots=group.empty_slots, cost=group.cost, vat_rate=package.vat_rate,
            contents=[
                {"product": products[pk].name, "sku": products[pk].sku or "", "quantity": quantity}
                for pk, quantity in sorted(group.contents.items())
            ],
        ))
    return snapshots


def restore_order_stock(order):
    """Reintegra le quantità di prodotti e confezioni dell’ordine nella transazione corrente."""
    for line in order.lines.exclude(product_id=None).order_by("product_id"):
        Product.objects.filter(pk=line.product_id).update(
            stock_quantity=F("stock_quantity") + line.quantity,
        )
    for group in order.packages.exclude(package_id=None).order_by("package_id"):
        Confezione.objects.filter(pk=group.package_id).update(
            stock_quantity=F("stock_quantity") + group.quantity,
        )



@transaction.atomic
def cancel_order(order, *, reason, notify):
    """Annulla l’ordine con la causale e l’eventuale notifica. Restituisce True se lo stato è cambiato."""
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
