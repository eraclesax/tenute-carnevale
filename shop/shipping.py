from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import F

from product_packaging.models import TariffaSpedizione
from product_packaging.packing import PackedGroup


@dataclass(frozen=True)
class ShipmentQuote:
    rate: TariffaSpedizione
    packing: tuple[PackedGroup, ...]
    cost: Decimal


def eligible_rates(rates, products, packing, allowed_products):
    """Restituisce la prima tariffa valida per servizio dato un gruppo di colli e i relativi prodotti."""
    quantities = {}
    weight = Decimal("0")
    volume = Decimal("0")
    for group in packing:
        weight += group.package.peso * group.quantity
        volume += group.package.altezza * group.package.larghezza * group.package.lunghezza * group.quantity
        for product_id, quantity in group.contents.items():
            quantities[product_id] = quantities.get(product_id, 0) + quantity
    weight += sum(products[pk].shipping_weight_kg * quantity for pk, quantity in quantities.items())

    eligible = {}
    for rate in rates:
        allowed = allowed_products[rate.servizio_id]
        if allowed and not allowed.issuperset(quantities):
            continue
        if rate.fino_a_kg is not None and weight >= rate.fino_a_kg:
            continue
        if rate.fino_a_cm3 is not None and volume >= rate.fino_a_cm3:
            continue
        coefficient = rate.servizio.coefficiente_pesovolumetrico
        if coefficient and rate.fino_a_pesovolumetrico is not None:
            # Confronta senza dividere per evitare di arrotondare il peso volumetrico alla soglia.
            limit = rate.fino_a_pesovolumetrico
            if weight >= limit or volume >= limit * coefficient:
                continue
        eligible.setdefault(rate.servizio_id, rate)
    return eligible.values()


def shipping_plans(country, lines, packing, round_to_unit):
    """Restituisce i preventivi singoli e l’opzione a due spedizioni più economica se conveniente o necessaria."""
    products = {line["product"].pk: line["product"] for line in lines}
    if not packing or any(item.shipping_weight_kg is None or item.shipping_weight_kg < 0 for item in products.values()):
        return []
    rates = list(TariffaSpedizione.objects.filter(
        zona__paesi__paese=country, servizio__attivo=True,
    ).select_related("servizio").prefetch_related("servizio__prodotti_ammessi").order_by(
        "servizio_id", F("fino_a_kg").asc(nulls_last=True), F("fino_a_cm3").asc(nulls_last=True),
        F("fino_a_pesovolumetrico").asc(nulls_last=True), "pk",
    ))
    if not rates:
        return []
    allowed_products = {
        rate.servizio_id: {product.pk for product in rate.servizio.prodotti_ammessi.all()} for rate in rates
    }
    groups = tuple(packing)

    def options(part):
        """Converte le tariffe valide per i colli in preventivi ordinabili per costo."""
        return [
            ShipmentQuote(rate, part, rounded_checkout_cost(rate.importo_con_carburante, round_to_unit))
            for rate in eligible_rates(rates, products, part, allowed_products)
        ]

    plans = [(quote,) for quote in options(groups)]
    best_cost = min((plan[0].cost for plan in plans), default=Decimal("Infinity"))
    best_split = None
    size = len(groups)
    # Oltre dieci gruppi prova a separarne uno alla volta per limitare il lavoro al checkout.
    masks = range(1, 1 << (size - 1)) if size <= 10 else (1 << index for index in range(size))
    for mask in masks:
        left = tuple(group for index, group in enumerate(groups) if mask & (1 << index))
        right = tuple(group for index, group in enumerate(groups) if not mask & (1 << index))
        first = min(options(left), key=lambda quote: quote.cost, default=None)
        if first is None:
            continue
        second = min(options(right), key=lambda quote: quote.cost, default=None)
        if second and first.cost + second.cost < best_cost:
            best_cost = first.cost + second.cost
            best_split = (first, second)
    if best_split:
        plans.append(best_split)
    return plans


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)
