import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Exists, F, OuterRef, Q

from product_packaging.ecoparcel import EcoparcelError, shipping_options
from product_packaging.models import ServizioSpedizione, TariffaSpedizione


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShippingQuote:
    service: ServizioSpedizione
    amount: Decimal
    source_key: str


def shipping_quotes(country, lines, packing):
    """Restituisce una tariffa per servizio compatibile con l’intero carrello e la destinazione."""
    product_ids = {line["product"].pk for line in lines}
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
        zona__paesi__paese=country, servizio__attivo=True, servizio__ecoparcel_live_rates=False,
        importo__isnull=False,
    ).annotate(
        allowed_count=Count("servizio__prodotti_ammessi"),
        matching_count=Count("servizio__prodotti_ammessi", filter=Q(servizio__prodotti_ammessi__in=product_ids)),
    ).filter(
        Q(allowed_count=0) | Q(matching_count=len(product_ids)),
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


def ecoparcel_amount(country, lines, package):
    """Restituisce il prezzo EUR a domicilio per un singolo collo, oppure None se indisponibile."""
    weights = [(line["product"].shipping_weight_kg, line["quantity"]) for line in lines]
    weights.append((package.peso, 1))
    if any(kg is None or kg < 0 for kg, _ in weights):
        return None
    weight = sum((kg * quantity for kg, quantity in weights), Decimal("0"))
    try:
        quote = shipping_options(
            "IT", country, weight=max(Decimal("1"), weight),
            length=package.lunghezza, width=package.larghezza, height=package.altezza,
        )
    except EcoparcelError as exc:
        logger.info("Preventivo Ecoparcel non disponibile per %s: %s", country, exc)
        return None
    if quote.currency != "EUR":
        return None
    return next((rate.total for rate in quote.rates if rate.transportation_type == "door_to_door"), None)


def checkout_shipping_quotes(country, lines, packing):
    """Restituisce preventivi manuali e Ecoparcel, ciascuno con le proprie regole di disponibilità."""
    quotes = [
        ShippingQuote(rate.servizio, rate.importo_con_carburante, f"manual:{rate.pk}")
        for rate in shipping_quotes(country, lines, packing)
    ]
    if len(packing) != 1 or packing[0].quantity != 1:
        return quotes

    product_ids = {line["product"].pk for line in lines}
    if not product_ids:
        return quotes
    coverage = TariffaSpedizione.objects.filter(servizio_id=OuterRef("pk"), zona__paesi__paese=country)
    services = list(ServizioSpedizione.objects.filter(
        Exists(coverage), attivo=True, ecoparcel_live_rates=True,
    ).annotate(
        matching_count=Count("prodotti_ammessi", filter=Q(prodotti_ammessi__in=product_ids)),
    ).filter(matching_count=len(product_ids)).order_by("pk"))
    if services:
        amount = ecoparcel_amount(country, lines, packing[0].package)
        if amount is not None:
            quotes.extend(ShippingQuote(service, amount, f"ecoparcel:{service.pk}") for service in services)
    return quotes


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)
