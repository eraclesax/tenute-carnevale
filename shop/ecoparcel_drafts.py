import json
import logging
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from hashlib import sha256
from itertools import islice

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from product_packaging.ecoparcel import EcoparcelError, delete_draft, deposit_points, save_draft

from .models import EcoparcelDraft, Order


logger = logging.getLogger(__name__)


class IncompleteEcoparcelDestination(EcoparcelError):
    def __init__(self, fields):
        self.labels = tuple(label for _, label in fields)
        super().__init__("Campi di spedizione Ecoparcel mancanti: " + ", ".join(key for key, _ in fields))


def sender_details():
    """Legge dall’ambiente i dati del mittente necessari a creare la bozza."""
    try:
        details = json.loads(settings.ECOPARCEL_SHIPPER_DETAILS)
        required = ("country", "contact_name", "address", "city", "postcode", "phone", "email_address")
        if not isinstance(details, dict) or any(
            not isinstance(details.get(key), str) or not details[key].strip() for key in required
        ):
            raise ValueError
        return {key: details[key].strip() for key in (*required, "company", "county") if isinstance(details.get(key), str)}
    except (TypeError, ValueError):
        raise EcoparcelError("Dati del mittente Ecoparcel incompleti o non validi.") from None


def destination_details(details):
    """Traduce i dati di spedizione del checkout nei campi del destinatario Ecoparcel."""
    required = (
        ("shipping_first_name", _("Nome")), ("shipping_last_name", _("Cognome")),
        ("shipping_address_line_1", _("Indirizzo e numero civico")),
        ("shipping_city", _("Città/Località")), ("shipping_country", _("Paese")),
        ("shipping_postal_code", _("Codice postale")), ("phone", _("Numero di telefono")), ("email", _("Email")),
    )
    missing = [(key, label) for key, label in required if not details.get(key, "").strip()]
    if missing:
        raise IncompleteEcoparcelDestination(missing)

    destination = {
        "country": details["shipping_country"],
        "contact_name": f"{details['shipping_first_name']} {details['shipping_last_name']}",
        "address": " ".join(filter(None, (details["shipping_address_line_1"], details["shipping_address_line_2"]))),
        "city": details["shipping_city"],
        "postcode": details["shipping_postal_code"],
        "phone": details["phone"],
        "email_address": details["email"],
    }
    if details["shipping_region"]:
        destination["county"] = details["shipping_region"]
    return destination


def packed_parcels(lines, packing):
    """Converte le confezioni assegnate al carrello in singoli colli con peso e valore effettivi."""
    products = {line["product"].pk: line for line in lines}
    parcels = []
    for group in packing:
        package = group.package
        if not all((package.altezza, package.larghezza, package.lunghezza)) or package.peso is None:
            raise EcoparcelError("Peso o dimensioni della confezione Ecoparcel mancanti.")
        # Riserva almeno un prodotto per scatola, poi riempi fino alla capacità disponibile.
        units = (products[pk] for pk, count in sorted(group.contents.items()) for _ in range(count))
        remaining_units = sum(group.contents.values())
        for remaining_boxes in range(group.quantity, 0, -1):
            box = list(islice(units, min(package.capacita, remaining_units - remaining_boxes + 1)))
            if not box or any(line["product"].shipping_weight_kg is None for line in box):
                raise EcoparcelError("Contenuto o peso del collo Ecoparcel mancante.")
            remaining_units -= len(box)
            weight = package.peso + sum(line["product"].shipping_weight_kg for line in box)
            value = sum(line["unit_price"] for line in box)
            parcels.append({
                "width": package.larghezza, "height": package.altezza, "length": package.lunghezza,
                "weight": str(max(Decimal("1"), weight).quantize(Decimal("0.01"), rounding=ROUND_CEILING)),
                "value": str(value.quantize(Decimal("0.01"))),
                "description": ", ".join(dict.fromkeys(str(line["product"].name) for line in box))[:64],
            })
    if not parcels:
        raise EcoparcelError("Nessun collo disponibile per Ecoparcel.")
    return parcels


def quote_draft(service, checkout, lines, packing, *, mode, refresh=False):
    """Restituisce la bozza non pagata e il totale EUR per servizio, recapito e colli del checkout."""
    fields = {
        "consignee_details": destination_details(checkout["details"]),
        "shipper_details": sender_details(),
        "parcels": packed_parcels(lines, packing),
        "transportation_type": mode,
        "package_type": service.ecoparcel_package_type,
        "addons": [name for name, enabled in (
            ("additional_protection", service.ecoparcel_additional_protection),
            ("flexible_cancellation", service.ecoparcel_flexible_cancellation),
        ) if enabled],
    }
    fingerprint = sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    record, _ = EcoparcelDraft.objects.get_or_create(
        checkout_reference=checkout["reference"], service=service, transportation_type=mode,
    )
    with transaction.atomic():
        draft = EcoparcelDraft.objects.select_for_update().filter(pk=record.pk).first()
        if draft is None or draft.retained or Order.objects.filter(reference=checkout["reference"]).exists():
            raise EcoparcelError("La bozza Ecoparcel è già associata a un ordine.")
        if (
            not refresh and draft.amount is not None and draft.fingerprint == fingerprint
            and draft.updated_at >= timezone.now() - timedelta(minutes=5)
        ):
            return draft
        if mode.endswith("_to_locker") and draft.delivery_point:
            if draft.fingerprint != fingerprint:
                draft.delivery_point = {}
            fields["consignee_details"]["pudo_point"] = draft.delivery_point.get("id")
        fields["customer_reference"] = f"TC-WEB-{draft.pk}"
        try:
            result = save_draft(fields, draft.remote_id)
        except EcoparcelError as exc:
            if not draft.remote_id or exc.status != 404:
                raise
            draft.delivery_point = {}
            fields["consignee_details"].pop("pudo_point", None)
            result = save_draft(fields)
        draft.remote_id = result["id"]
        draft.fingerprint = fingerprint
        draft.transportation_type = fields["transportation_type"]
        draft.amount = draft_amount(
            result, provisional=mode.endswith("_to_locker") and not draft.delivery_point,
        )
        draft.save()
    if draft.amount is None:
        logger.warning(
            "Bozza Ecoparcel %s (%s): prezzo non utilizzabile (valuta %s, avvisi presenti: %s, dogana incompleta: %s).",
            draft.pk, mode, "EUR" if result.get("currency", "EUR") == "EUR" else "diversa da EUR",
            bool(result.get("warnings")), result.get("customs_status") == "missing",
        )
        raise EcoparcelError("La bozza Ecoparcel non contiene un prezzo EUR valido per questa spedizione.")
    return draft


def locker_points(draft):
    """Restituisce i punti compatibili con la bozza, limitati ai dati mostrati al cliente."""
    fields = ("id", "name", "address", "postcode", "city", "distance_km", "latitude", "longitude")
    return [
        {key: value for key, value in point.items() if key in fields and isinstance(value, (str, int, float))}
        for point in deposit_points(draft.remote_id, for_consignee=True)
    ]


def select_delivery_point(draft, point):
    """Salva il punto verificato sulla bozza non pagata e restituisce il prezzo aggiornato."""
    with transaction.atomic():
        current = EcoparcelDraft.objects.select_for_update().get(pk=draft.pk)
        if current.retained or current.fingerprint != draft.fingerprint or current.remote_id != draft.remote_id:
            raise EcoparcelError("Il preventivo del locker è cambiato.")
        result = save_draft({"consignee_details": {"pudo_point": point["id"]}}, current.remote_id)
        current.amount = draft_amount(result)
        current.delivery_point = point
        current.save(update_fields=("amount", "delivery_point", "updated_at"))
    return current.amount


def draft_amount(result, *, provisional=False):
    """Legge il totale EUR della bozza, tollerando gli avvisi prima della scelta del locker."""
    if (
        (result.get("warnings") and not provisional) or result.get("currency", "EUR") != "EUR"
        or result.get("customs_status") == "missing"
    ):
        return None
    try:
        price = Decimal(str(result["total_price"]))
        if price.is_finite() and 0 < price < Decimal("100000000"):
            return price.quantize(Decimal("0.01"))
    except (KeyError, InvalidOperation):
        pass
    return None


def remove_unused_drafts(candidates):
    """Elimina le bozze non associate candidate e restituisce il numero di successi e di errori."""
    candidates = candidates.filter(retained=False, order__isnull=True)
    removed = failed = 0
    for pk in list(candidates.values_list("pk", flat=True)):
        with transaction.atomic():
            draft = candidates.select_for_update().filter(pk=pk).first()
            if draft is None:
                continue
            try:
                if draft.remote_id:
                    delete_draft(draft.remote_id)
            except EcoparcelError as exc:
                failed += 1
                logger.warning("Bozza TC-WEB-%s: eliminazione Ecoparcel non confermata (%s).", draft.pk, exc)
                continue
            draft.delete()
            removed += 1
    return removed, failed


def discard_alternative_drafts(checkout_reference):
    """Elimina le alternative del checkout dopo il salvataggio definitivo dell’ordine Django."""
    remove_unused_drafts(EcoparcelDraft.objects.filter(checkout_reference=checkout_reference))
