import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Exists, F, OuterRef, Q

from product_packaging.ecoparcel import EcoparcelError
from product_packaging.models import ServizioSpedizione, TariffaSpedizione


from .ecoparcel_drafts import IncompleteEcoparcelDestination, quote_draft


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShippingQuote:
    service: ServizioSpedizione
    amount: Decimal
    source_key: str
    draft_id: int | None = None
    draft_fingerprint: str = ""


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


def checkout_shipping_quotes(country, lines, packing, checkout, *, refresh=False):
    """Restituisce i preventivi disponibili e le etichette dei dati mancanti per Ecoparcel."""
    quotes = [
        ShippingQuote(rate.servizio, rate.importo_con_carburante, f"manual:{rate.pk}")
        for rate in shipping_quotes(country, lines, packing)
    ]
    if not packing:
        return quotes, ()

    product_ids = {line["product"].pk for line in lines}
    if not product_ids:
        return quotes, ()
    coverage = TariffaSpedizione.objects.filter(servizio_id=OuterRef("pk"), zona__paesi__paese=country)
    services = list(ServizioSpedizione.objects.filter(
        Exists(coverage), attivo=True, ecoparcel_live_rates=True,
    ).annotate(
        matching_count=Count("prodotti_ammessi", filter=Q(prodotti_ammessi__in=product_ids)),
    ).filter(matching_count=len(product_ids)).order_by("pk"))
    for service in services:
        try:
            draft = quote_draft(service, checkout, lines, packing, refresh=refresh)
        except IncompleteEcoparcelDestination as exc:
            logger.info("Preventivo Ecoparcel non disponibile per %s: %s", country, exc)
            return quotes, exc.labels
        except EcoparcelError as exc:
            logger.info("Preventivo Ecoparcel non disponibile per %s: %s", country, exc)
            continue
        quotes.append(ShippingQuote(
            service, draft.amount, f"ecoparcel:{draft.pk}:{draft.fingerprint}", draft.pk, draft.fingerprint,
        ))
    return quotes, ()


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)
