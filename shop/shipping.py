import logging
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

from django.core.exceptions import ValidationError
from django.db.models import Case, Count, Exists, F, OuterRef, Q, Value, When

from product_packaging.ecoparcel import EcoparcelError
from product_packaging.models import (
    ALL_SHIPPING_COUNTRIES, PaeseZonaSpedizione, ServizioSpedizione, TariffaSpedizione, ZonaSpedizione,
)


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


def destination_zone_ids(country, postcode):
    """Restituisce le zone che coprono sia il paese sia il codice postale."""
    zones = ZonaSpedizione.objects.filter(paesi__paese__in=(country, ALL_SHIPPING_COUNTRIES)).distinct()
    return [zone.pk for zone in zones if zone.covers_postcode(postcode)]


def shipping_quotes(zone_ids, lines, packing, *, country):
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
    specific_country = PaeseZonaSpedizione.objects.filter(zona_id=OuterRef("zona_id"), paese=country)
    rates = TariffaSpedizione.objects.filter(
        zona_id__in=zone_ids, servizio__attivo=True, servizio__ecoparcel_live_rates=False,
    ).exclude(formula_importo="").filter(
        Q(fino_a_kg__gt=weight) | Q(fino_a_kg__isnull=True),
        Q(fino_a_cm3__gt=volume) | Q(fino_a_cm3__isnull=True),
    ).annotate(
        allowed_count=Count("servizio__prodotti_ammessi"),
        matching_count=Count("servizio__prodotti_ammessi", filter=Q(servizio__prodotti_ammessi__in=product_ids)),
    ).filter(
        Q(allowed_count=0) | Q(matching_count=len(product_ids)),
    ).select_related("servizio").order_by(
        "servizio_id", Exists(specific_country).desc(),
        Case(When(~Q(zona__cap_inclusi=""), then=Value(0)), When(~Q(zona__cap_esclusi=""), then=Value(1)), default=Value(2)),
        F("fino_a_kg").asc(nulls_last=True), F("fino_a_cm3").asc(nulls_last=True),
        F("pesovolumetrico_max").asc(nulls_last=True),
        F("pesovolumetrico_min").desc(nulls_last=True), "pk",
    )
    eligible = {}
    for rate in rates:
        if rate.servizio_id in eligible:
            continue
        coefficient = rate.servizio.coefficiente_pesovolumetrico
        # Confronta la parte volumetrica senza divisione per conservare le soglie esatte.
        maximum = rate.pesovolumetrico_max
        minimum = rate.pesovolumetrico_min
        if maximum is not None and (weight > maximum or (coefficient and volume > maximum * coefficient)):
            continue
        if minimum is not None and weight < minimum and (not coefficient or volume < minimum * coefficient):
            continue
        volumetric_weight = max(weight, volume / coefficient) if coefficient else weight
        try:
            amount = rate.importo_con_carburante(peso=weight, volume=volume, peso_volumetrico=volumetric_weight)
        except ValidationError as exc:
            logger.warning("Tariffa di spedizione %s non calcolabile: %s", rate.pk, exc.message)
            continue
        eligible[rate.servizio_id] = ShippingQuote(rate.servizio, amount, f"manual:{rate.pk}")
    return eligible.values()


def eligible_ecoparcel_services(zone_ids, lines):
    """Restituisce i servizi Ecoparcel compatibili con destinazione e prodotti."""
    product_ids = {line["product"].pk for line in lines}
    if not product_ids:
        return ServizioSpedizione.objects.none()
    coverage = TariffaSpedizione.objects.filter(servizio_id=OuterRef("pk"), zona_id__in=zone_ids)
    return ServizioSpedizione.objects.filter(
        Exists(coverage), attivo=True, ecoparcel_live_rates=True,
    ).annotate(
        matching_count=Count("prodotti_ammessi", filter=Q(prodotti_ammessi__in=product_ids)),
    ).filter(matching_count=len(product_ids)).order_by("pk")


def checkout_shipping_quotes(country, lines, packing, checkout, *, zone_ids, services=(), submitted_method="", submitted_point=""):
    """Quota corriere e locker e aggiorna la bozza selezionata prima della conferma."""
    quotes = list(shipping_quotes(zone_ids, lines, packing, country=country))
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
                    logger.warning(
                        "Bozza Ecoparcel %s (%s, %s): nessun punto di ritiro utilizzabile restituito dall’API.",
                        draft.pk, mode, country,
                    )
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
                    logger.warning("Bozza Ecoparcel %s (%s): prezzo non valido dopo la scelta del punto.", draft.pk, mode)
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
