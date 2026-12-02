import json
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from django.conf import settings


class EcoparcelError(Exception):
    pass


@dataclass(frozen=True)
class EcoparcelRate:
    transportation_type: str
    net: Decimal
    vat: Decimal
    total: Decimal
    delivery_hours: int


@dataclass(frozen=True)
class EcoparcelQuote:
    currency: str
    rates: tuple[EcoparcelRate, ...]


def shipping_options(country_from, country_to, *, weight, length, width, height, package_type="parcel"):
    """Richiede le tariffe Ecoparcel per un collo e restituisce importi e tempi per ogni servizio."""
    token = settings.ECOPARCEL_API_TOKEN
    if not token:
        raise EcoparcelError("Configura ECOPARCEL_API_TOKEN prima di richiedere un preventivo.")

    country_from = country_from.upper()
    country_to = country_to.upper()
    if any(not re.fullmatch(r"[A-Z]{2}", country) for country in (country_from, country_to)):
        raise EcoparcelError("Inserisci i paesi come codici ISO a due lettere, per esempio IT e DE.")
    try:
        dimensions = {name: Decimal(str(value)) for name, value in (
            ("weight", weight), ("length", length), ("width", width), ("height", height),
        )}
    except InvalidOperation:
        raise EcoparcelError("Peso e dimensioni devono essere numeri.") from None
    if any(not value.is_finite() or value <= 0 for value in dimensions.values()):
        raise EcoparcelError("Peso e dimensioni devono essere maggiori di zero.")
    if package_type not in {"parcel", "pallet"}:
        raise EcoparcelError("Il tipo di collo deve essere parcel o pallet.")

    # L’API accetta al massimo due decimali. Arrotonda per eccesso per non sottostimare il collo.
    for name, value in dimensions.items():
        if value.as_tuple().exponent < -2:
            dimensions[name] = value.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    measurements = {name: format(value, "f") for name, value in dimensions.items()}
    query = urlencode({
        "country_from": country_from, "country_to": country_to, "package_type": package_type, **measurements,
    })
    connection = HTTPSConnection("www.ecoparcel.eu", timeout=5)
    try:
        connection.request("GET", f"/api/shipping_price/options/?{query}", headers={
            "Authorization": f"Token {token}", "Accept": "application/json",
        })
        response = connection.getresponse()
        payload = response.read(65537)
        if len(payload) > 65536:
            raise EcoparcelError("La risposta del preventivo Ecoparcel è troppo grande.")
        data = json.loads(payload)
        if response.status == 400:
            raise EcoparcelError(f"Ecoparcel ha restituito HTTP {response.status} durante il preventivo, con errore: {data["error"]}")
        if response.status != 200:
            raise EcoparcelError(f"Ecoparcel ha restituito HTTP {response.status} durante il preventivo. Dati restituiti: {data}")
    except (OSError, HTTPException, ValueError):
        raise EcoparcelError("Impossibile completare la richiesta del preventivo Ecoparcel.") from None
    finally:
        connection.close()

    try:
        currency = data["currency"]
        rates = tuple(
            EcoparcelRate(
                rate["transportation_type"], Decimal(str(rate["transportation_amount"])),
                Decimal(str(rate["vat_amount"])), Decimal(str(rate["amount"])), rate["delivery_time"],
            )
            for rate in data["rates"]
        )
        if not re.fullmatch(r"[A-Z]{3}", currency):
            raise ValueError
        for rate in rates:
            if (
                not isinstance(rate.transportation_type, str)
                or type(rate.delivery_hours) is not int or rate.delivery_hours < 0
                or any(not amount.is_finite() or amount < 0 for amount in (rate.net, rate.vat, rate.total))
            ):
                raise ValueError
    except (InvalidOperation, KeyError, TypeError, ValueError):
        raise EcoparcelError("Ecoparcel ha restituito un preventivo in un formato inatteso.") from None
    return EcoparcelQuote(currency, rates)


def benchmark_request(method, path, authorization, *, expected, body=None):
    """Esegue una chiamata di benchmark Ecoparcel e restituisce il JSON o None per una cancellazione."""
    headers = {"Authorization": authorization, "Accept": "application/json"}
    payload = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body)

    connection = HTTPSConnection("www.ecoparcel.eu", timeout=10)
    try:
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        if response.status not in expected:
            raise EcoparcelError(f"Ecoparcel ha risposto HTTP {response.status} a {method}.")
        if method == "DELETE":
            return None
        data = response.read(65537)
        if len(data) > 65536:
            raise EcoparcelError("Risposta Ecoparcel troppo grande.")
        return json.loads(data)
    except (OSError, HTTPException, ValueError):
        raise EcoparcelError(f"Richiesta Ecoparcel {method} non riuscita o scaduta.") from None
    finally:
        connection.close()
