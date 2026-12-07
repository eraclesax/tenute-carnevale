import logging
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Exists, F, OuterRef, Q

from product_packaging.ecoparcel import EcoparcelError, shipping_options
from product_packaging.models import ServizioSpedizione, TariffaSpedizione


from .ecoparcel_drafts import IncompleteEcoparcelDestination, draft_fields, shipment_fingerprint


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShippingQuote:
    service: ServizioSpedizione
    amount: Decimal
    source_key: str
    mode: str = ""
    points: tuple = ()
    delivery_point_id: str = ""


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


def eligible_ecoparcel_services(country, lines):
    """Restituisce i servizi Ecoparcel compatibili con destinazione e prodotti."""
    product_ids = {line["product"].pk for line in lines}
    if not product_ids:
        return ServizioSpedizione.objects.none()
    coverage = TariffaSpedizione.objects.filter(servizio_id=OuterRef("pk"), zona__paesi__paese=country)
    return ServizioSpedizione.objects.filter(
        Exists(coverage), attivo=True, ecoparcel_live_rates=True,
    ).annotate(
        matching_count=Count("prodotti_ammessi", filter=Q(prodotti_ammessi__in=product_ids)),
    ).filter(matching_count=len(product_ids)).order_by("pk")


def rapid_amount(fields, mode, responses):
    """Somma le tariffe Ecoparcel per singolo collo, riusando i preventivi di colli identici."""
    origin = fields["shipper_details"]["country"]
    country = fields["consignee_details"]["country"]
    package_type = fields["package_type"]
    dimensions = Counter(
        tuple(parcel[name] for name in ("weight", "length", "width", "height"))
        for parcel in fields["parcels"]
    )
    total = Decimal("0.00")
    for (weight, length, width, height), quantity in dimensions.items():
        key = (origin, country, package_type, weight, length, width, height)
        if key not in responses:
            try:
                responses[key] = shipping_options(
                    origin, country, package_type=package_type, weight=weight, length=length, width=width, height=height,
                )
            except EcoparcelError:
                responses[key] = None
                raise
        response = responses[key]
        if response is None or response.currency != "EUR":
            return None
        rate = next((rate for rate in response.rates if rate.transportation_type == mode), None)
        if rate is None:
            return None
        total += rate.total * quantity
    return rounded_checkout_cost(total, False)


def checkout_shipping_quotes(country, lines, packing, checkout, *, services=()):
    """Mostra le tariffe manuali e i preventivi rapidi senza creare bozze."""
    quotes = [
        ShippingQuote(rate.servizio, rate.importo_con_carburante, f"manual:{rate.pk}")
        for rate in shipping_quotes(country, lines, packing)
    ]
    review = checkout.get("ecoparcel_review", {})
    responses = {}
    for service in services:
        origin = service.ecoparcel_transportation_type.split("_to_")[0]
        for mode in (f"{origin}_to_door", f"{origin}_to_locker"):
            try:
                fields = draft_fields(service, checkout, lines, packing, mode)
                fingerprint = shipment_fingerprint(fields)
                source = f"ecoparcel:{service.pk}:{mode}:{fingerprint}"
                if review.get("source") == source:
                    amount = Decimal(review["amount"])
                    points = tuple(review.get("points", ()))
                    point_id = review.get("point_id", "")
                else:
                    amount = rapid_amount(fields, mode, responses)
                    points, point_id = (), ""
            except IncompleteEcoparcelDestination as exc:
                logger.info("Preventivo Ecoparcel non disponibile per %s: %s", country, exc)
                return quotes, exc.labels
            except EcoparcelError as exc:
                logger.info("Preventivo Ecoparcel %s non disponibile per %s: %s", mode, country, exc)
                continue
            if amount is not None:
                quotes.append(ShippingQuote(service, amount, source, mode, points, point_id))
    return quotes, ()


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)
