from decimal import Decimal, ROUND_HALF_UP

from product_packaging.models import TariffaSpedizione


def shipping_quotes(country, lines, packing):
    """Restituisce le tariffe applicabili al paese di destinazione per il peso dei prodotti e delle confezioni."""
    weights = [(line["product"].shipping_weight_kg, line["quantity"]) for line in lines]
    if any(kg is None or kg < 0 for kg, _ in weights):
        return ()
    weight = sum((kg * quantity for kg, quantity in weights), Decimal("0"))
    weight += sum((group.package.peso * group.quantity for group in packing), Decimal("0"))
    rates = TariffaSpedizione.objects.filter(
        zona__paesi__paese=country, servizio__attivo=True,
    ).select_related("servizio").order_by("servizio_id", "fino_a_kg")
    flat = {}
    weighted = {}
    for rate in rates:
        if rate.fino_a_kg is None:
            flat[rate.servizio_id] = rate
        elif weight <= rate.fino_a_kg:
            weighted.setdefault(rate.servizio_id, rate)
    return (flat | weighted).values()


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)


def cash_on_delivery_fee(service, previous_total, round_to_unit):
    """Calcola il supplemento da servizio e totale precedente, o restituisce None se non disponibile."""
    if not service.permette_contrassegno:
        return None
    percentage = service.contrassegno_percentuale / Decimal("100")
    fee = (service.contrassegno_quota_fissa + previous_total * percentage) / (1 - percentage)
    return rounded_checkout_cost(fee, round_to_unit)
