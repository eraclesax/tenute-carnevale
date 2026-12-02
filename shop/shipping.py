from decimal import Decimal, ROUND_HALF_UP

from django.db.models import F

from product_packaging.models import TariffaSpedizione


def shipping_quotes(country, lines, packing):
    """Restituisce una tariffa per servizio compatibile con il paese, il peso e il volume dei colli."""
    weights = [(line["product"].shipping_weight_kg, line["quantity"]) for line in lines]
    weights.extend((group.package.peso, group.quantity) for group in packing)
    if any(kg is None or kg < 0 for kg, _ in weights):
        return ()
    weight = sum((kg * quantity for kg, quantity in weights), Decimal("0"))
    volume = sum(
        (group.package.altezza * group.package.larghezza * group.package.lunghezza * group.quantity
         for group in packing),
        Decimal("0"),
    )
    rates = TariffaSpedizione.objects.filter(
        zona__paesi__paese=country, servizio__attivo=True,
    ).select_related("servizio").order_by(
        "servizio_id", F("fino_a_kg").asc(nulls_last=True), F("fino_a_cm3").asc(nulls_last=True),
        F("fino_a_pesovolumetrico").asc(nulls_last=True), "pk",
    )
    eligible = {}
    for rate in rates:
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
