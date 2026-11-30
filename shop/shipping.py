from decimal import Decimal

from product_packaging.models import TariffaSpedizione


def shipping_quotes(country, lines):
    weights = [(line["product"].shipping_weight_kg, line["quantity"]) for line in lines]
    weight = (
        sum((kg * quantity for kg, quantity in weights), Decimal("0"))
        if all(kg is not None and kg >= 0 for kg, _ in weights) else None
    )
    rates = TariffaSpedizione.objects.filter(
        zona__paesi__paese=country, servizio__attivo=True,
    ).select_related("servizio").order_by("servizio_id", "fino_a_kg")
    flat = {}
    weighted = {}
    for rate in rates:
        if rate.fino_a_kg is None:
            flat[rate.servizio_id] = rate
        elif weight is not None and weight <= rate.fino_a_kg:
            weighted.setdefault(rate.servizio_id, rate)
    return {
        f"{rate.pk}:{rate.importo:.2f}": rate
        for rate in (flat | weighted).values()
    }
