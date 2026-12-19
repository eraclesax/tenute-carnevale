import logging
from functools import lru_cache
from ipaddress import IPv6Address, ip_address, ip_network

from django.conf import settings
from django.contrib.gis.geoip2 import GeoIP2, GeoIP2Exception
from django.core.exceptions import ImproperlyConfigured
from django_countries import countries
from geoip2.errors import AddressNotFoundError
from maxminddb.errors import InvalidDatabaseError


logger = logging.getLogger(__name__)


def parse_ip(value):
    """Converte una stringa in un indirizzo IPv4 o IPv6. Restituisce None per input non validi."""
    if not isinstance(value, str) or "%" in value:
        return None
    try:
        address = ip_address(value.strip())
    except ValueError:
        return None
    if isinstance(address, IPv6Address) and address.ipv4_mapped is not None:
        return address.ipv4_mapped
    return address


@lru_cache(maxsize=1)
def geoip_reader(path):
    """Apre il database GeoIP al percorso indicato e restituisce il lettore, oppure None in caso di errore."""
    try:
        return GeoIP2(path=path)
    except (GeoIP2Exception, InvalidDatabaseError, OSError, ValueError):
        logger.warning("Database GeoIP locale non disponibile. Verifica il file MMDB e i permessi.")
        return None


def ip_location(address):
    """Restituisce il codice del paese e la regione dell’IP, se disponibili nel file MMDB."""
    path = settings.GEOIP_PATH
    if not path or address is None or not address.is_global or address.is_multicast:
        return None, None
    try:
        reader = geoip_reader(path)
        if reader is None:
            return None, None
        if reader.is_city:
            record = reader.city(str(address))
            code = record["country_code"]
            region = record["region_name"] or record["region_code"]
        else:
            code = reader.country_code(str(address))
            region = None
        code = code if isinstance(code, str) and code in countries else None
        return code, region if isinstance(region, str) else None
    except AddressNotFoundError:
        return None, None
    except Exception:
        logger.warning("Impossibile leggere il database GeoIP locale.")
        return None, None


class ClientGeoIPMiddleware:
    def __init__(self, get_response):
        """Memorizza il gestore della richiesta e valida la configurazione dei proxy e del paese forzato."""
        self.get_response = get_response
        self.forced_location = (settings.FORCED_LOCATION or "").strip().upper() or None
        if self.forced_location and self.forced_location not in countries:
            raise ImproperlyConfigured("FORCED_LOCATION deve contenere un codice paese ISO a due lettere.")
        try:
            self.trusted_proxies = tuple(ip_network(network) for network in settings.TRUSTED_PROXY_NETWORKS)
        except ValueError as exc:
            raise ImproperlyConfigured("DJANGO_TRUSTED_PROXY_NETWORKS deve contenere indirizzi IP o reti CIDR valide.") from exc

    def __call__(self, request):
        """Aggiunge IP e paese del client alla richiesta e restituisce la risposta del gestore successivo."""
        address = parse_ip(request.META.get("REMOTE_ADDR"))
        if address is not None and any(address in network for network in self.trusted_proxies):
            address = parse_ip(request.headers.get("X-Real-IP"))
        request.client_ip = str(address) if address is not None else None
        request.client_ip_country_code, request.client_ip_region = ip_location(address)
        request.client_country_code = self.forced_location or request.client_ip_country_code
        return self.get_response(request)
