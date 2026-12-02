import json
from datetime import timedelta
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from hashlib import sha256
from itertools import islice

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from product_packaging.ecoparcel import EcoparcelError, save_draft

from .models import EcoparcelDraft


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


def quote_draft(service, checkout, lines, packing, *, refresh=False):
    """Restituisce la bozza non pagata e il totale EUR per servizio, recapito e colli del checkout."""
    fields = {
        "consignee_details": destination_details(checkout["details"]),
        "shipper_details": sender_details(),
        "parcels": packed_parcels(lines, packing),
        "transportation_type": service.ecoparcel_transportation_type,
        "package_type": service.ecoparcel_package_type,
        "addons": [name for name, enabled in (
            ("additional_protection", service.ecoparcel_additional_protection),
            ("flexible_cancellation", service.ecoparcel_flexible_cancellation),
        ) if enabled],
    }
    fingerprint = sha256(json.dumps(fields, sort_keys=True).encode()).hexdigest()
    record, _ = EcoparcelDraft.objects.get_or_create(
        checkout_reference=checkout["reference"], service=service,
    )
    with transaction.atomic():
        draft = EcoparcelDraft.objects.select_for_update().get(pk=record.pk)
        if draft.retained:
            raise EcoparcelError("La bozza Ecoparcel è già associata a un ordine.")
        if (
            not refresh and draft.amount is not None and draft.fingerprint == fingerprint
            and draft.updated_at >= timezone.now() - timedelta(minutes=5)
        ):
            return draft
        fields["customer_reference"] = f"TC-WEB-{draft.pk}"
        try:
            result = save_draft(fields, draft.remote_id)
        except EcoparcelError as exc:
            if not draft.remote_id or exc.status != 404:
                raise
            result = save_draft(fields)
        draft.remote_id = result["id"]
        draft.fingerprint = fingerprint
        draft.transportation_type = fields["transportation_type"]
        draft.amount = draft_amount(result)
        draft.save()
    if draft.amount is None:
        raise EcoparcelError("La bozza Ecoparcel non contiene un prezzo EUR valido per questa spedizione.")
    return draft


def draft_amount(result):
    """Legge il totale della bozza in EUR, oppure restituisce None per una tratta senza prezzo valido."""
    if (
        result.get("warnings") or result.get("currency", "EUR") != "EUR"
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
