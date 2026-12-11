import json
import logging
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_CEILING
from hashlib import sha256
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache


logger = logging.getLogger(__name__)


class EcoparcelError(Exception):
    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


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
    """Esegue una chiamata Ecoparcel e restituisce il JSON o None per una cancellazione."""
    endpoint = path.partition("?")[0]
    operation = f"{method} {endpoint}"
    headers = {"Authorization": authorization, "Accept": "application/json"}
    payload = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        payload = json.dumps(body)

        if method == "POST" and endpoint == "/api/order/" and settings.DEBUG and settings.ECOPARCEL_LOG_ORDER_PAYLOAD:
            logger.info("JSON inviato a Ecoparcel per %s: %s", operation, payload)

    connection = HTTPSConnection("www.ecoparcel.eu", timeout=10)
    try:
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        if response.status not in expected:
            if response.status == 400 and method == "POST" and endpoint == "/api/order/":
                error_body = response.read().decode("utf-8", errors="replace")
                logger.warning("Ecoparcel HTTP 400 per %s. Corpo della risposta: %s", operation, error_body)
            raise EcoparcelError(f"Ecoparcel ha risposto HTTP {response.status} a {operation}.", status=response.status)
        if method == "DELETE":
            return None
        data = response.read(65537)
        if len(data) > 65536:
            raise EcoparcelError(f"Risposta Ecoparcel troppo grande per {operation}.")
        return json.loads(data)
    except TimeoutError:
        raise EcoparcelError(f"Timeout Ecoparcel per {operation}.") from None
    except (OSError, HTTPException) as exc:
        raise EcoparcelError(f"Errore di connessione Ecoparcel per {operation} ({type(exc).__name__}).") from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise EcoparcelError(f"Risposta Ecoparcel vuota o non JSON per {operation}.") from None
    finally:
        connection.close()


def draft_authorization():
    """Restituisce l’header Bearer usando il token di accesso disponibile per la chiave configurata."""
    token = settings.ECOPARCEL_API_TOKEN
    if not token:
        raise EcoparcelError("Token Ecoparcel assente.")
    key = "ecoparcel-access:" + sha256(token.encode()).hexdigest()
    access = cache.get(key)
    if access is None:
        result = benchmark_request("POST", "/api/access/", f"Token {token}", expected=(200,))
        access = result.get("access") if isinstance(result, dict) else None
        if not isinstance(access, str) or not re.fullmatch(r"[A-Za-z0-9._-]+", access):
            raise EcoparcelError("Token di accesso Ecoparcel non valido.")
        cache.set(key, access, 25 * 60)
    return f"Bearer {access}"


def save_draft(fields, remote_id=""):
    """Crea o aggiorna una bozza con i campi forniti e restituisce il record Ecoparcel."""
    authorization = draft_authorization()
    if remote_id:
        result = benchmark_request("PUT", draft_path(remote_id), authorization, expected=(200,), body={
            **fields, "confirm_and_pay": False,
        })
    else:
        response = benchmark_request("POST", "/api/order/", authorization, expected=(201,), body={
            "orders": [fields], "confirm_and_pay": False,
        })
        try:
            result = response["orders"][0]
        except (KeyError, IndexError, TypeError):
            raise EcoparcelError("Risposta di creazione Ecoparcel inattesa.") from None
    if not isinstance(result, dict) or result.get("status") != "TEMP" or result.get("paid") is not False:
        raise EcoparcelError("Ecoparcel non ha restituito una bozza TEMP non pagata.")
    draft_path(result.get("id"))
    if remote_id and result["id"] != remote_id:
        raise EcoparcelError("Ecoparcel ha restituito una bozza diversa da quella richiesta.")
    return result


def draft_path(remote_id):
    """Restituisce il percorso API per un identificativo Ecoparcel valido."""
    if not isinstance(remote_id, str) or not re.fullmatch(r"[A-Za-z0-9]{6,12}", remote_id):
        raise EcoparcelError("Identificativo bozza Ecoparcel non valido.")
    return f"/api/order/{remote_id}/"


def deposit_points(remote_id, *, for_consignee=False):
    """Restituisce i punti disponibili per il mittente o il destinatario della bozza."""
    draft_path(remote_id)
    side = "for_consignee" if for_consignee else "for_shipper"
    query = urlencode({"order_id": remote_id, side: "true", "limit": 30, "distance_km": 50})
    data = benchmark_request("GET", f"/api/pudo/?{query}", draft_authorization(), expected=(200,))
    entries = data if isinstance(data, list) else [data]
    points = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise EcoparcelError("Elenco punti di deposito Ecoparcel inatteso.")
        group = entry.get("pudo_points", [entry])
        if not isinstance(group, list):
            raise EcoparcelError("Elenco punti di deposito Ecoparcel inatteso.")
        for point in group:
            if not isinstance(point, dict):
                continue
            point_id = point.get("id")
            if type(point_id) is int and point_id > 0:
                point_id = str(point_id)
            if isinstance(point_id, str) and point_id.strip() and len(point_id) <= 120:
                points.setdefault(point_id, {**point, "id": point_id})
    return list(points.values())


def delete_draft(remote_id):
    """Chiede a Ecoparcel di eliminare una bozza; considera già chiuso un riferimento assente."""
    benchmark_request("DELETE", draft_path(remote_id), draft_authorization(), expected=(204, 404))
