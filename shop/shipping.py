import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Count, Exists, F, OuterRef, Q

from product_packaging.ecoparcel import EcoparcelError
from product_packaging.models import ServizioSpedizione, TariffaSpedizione


from .ecoparcel_drafts import IncompleteEcoparcelDestination, locker_points, quote_draft, select_delivery_point


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ShippingQuote:
    service: ServizioSpedizione
    amount: Decimal
    source_key: str
    draft_id: int | None = None
    draft_fingerprint: str = ""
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


def checkout_shipping_quotes(country, lines, packing, checkout, *, services=(), submitted_method="", submitted_point=""):
    """Quota corriere e locker e aggiorna la bozza selezionata prima della conferma."""
    quotes = [
        ShippingQuote(rate.servizio, rate.importo_con_carburante, f"manual:{rate.pk}")
        for rate in shipping_quotes(country, lines, packing)
    ]
    selected_parts = submitted_method.split(":")
    selected_id = selected_parts[1] if len(selected_parts) == 5 and selected_parts[0] == "ecoparcel" else ""
    for service in services:
        origin = service.ecoparcel_transportation_type.split("_to_")[0]
        for mode in (f"{origin}_to_door", f"{origin}_to_locker"):
            try:
                draft = quote_draft(service, checkout, lines, packing, mode=mode)
                selected = str(draft.pk) == selected_id
                if selected and mode.endswith("_to_door"):
                    draft = quote_draft(service, checkout, lines, packing, mode=mode, refresh=True)
                points = tuple(locker_points(draft)) if mode.endswith("_to_locker") else ()
                if mode.endswith("_to_locker") and not points:
                    continue
                amount = draft.amount
                delivery_point_id = draft.delivery_point.get("id", "")
                if selected and points:
                    point = next((point for point in points if point["id"] == submitted_point), None)
                    if point is not None:
                        amount = select_delivery_point(draft, point)
                        delivery_point_id = point["id"]
                    else:
                        delivery_point_id = ""
                if amount is None:
                    continue
            except IncompleteEcoparcelDestination as exc:
                logger.info("Preventivo Ecoparcel non disponibile per %s: %s", country, exc)
                return quotes, exc.labels
            except EcoparcelError as exc:
                logger.info("Preventivo Ecoparcel %s non disponibile per %s: %s", mode, country, exc)
                continue
            quotes.append(ShippingQuote(
                service, amount, f"ecoparcel:{draft.pk}:{draft.fingerprint}", draft.pk, draft.fingerprint,
                mode, points, delivery_point_id,
            ))
    return quotes, ()


def rounded_checkout_cost(amount, round_to_unit):
    """Arrotonda l’importo Decimal all’euro o al centesimo, con i valori a metà verso l’alto."""
    return amount.quantize(Decimal("1") if round_to_unit else Decimal("0.01"), rounding=ROUND_HALF_UP)
