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
    try:
        return GeoIP2(path=path)
    except (GeoIP2Exception, InvalidDatabaseError, OSError, ValueError):
        logger.warning("Database GeoIP locale non disponibile. Verifica il file MMDB e i permessi.")
        return None


def country_code(address):
    path = settings.GEOIP_PATH
    if not path or address is None or not address.is_global or address.is_multicast:
        return None
    reader = geoip_reader(path)
    if reader is None:
        return None
    try:
        code = reader.country_code(str(address))
    except AddressNotFoundError:
        return None
    except (GeoIP2Exception, InvalidDatabaseError, OSError, ValueError):
        logger.warning("Impossibile leggere il database GeoIP locale.")
        return None
    return code if code in countries else None


class ClientGeoIPMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response
        self.forced_location = (settings.FORCED_LOCATION or "").strip().upper() or None
        if self.forced_location and self.forced_location not in countries:
            raise ImproperlyConfigured("FORCED_LOCATION deve contenere un codice paese ISO a due lettere.")
        try:
            self.trusted_proxies = tuple(ip_network(network) for network in settings.TRUSTED_PROXY_NETWORKS)
        except ValueError as exc:
            raise ImproperlyConfigured("DJANGO_TRUSTED_PROXY_NETWORKS deve contenere indirizzi IP o reti CIDR valide.") from exc

    def __call__(self, request):
        address = parse_ip(request.META.get("REMOTE_ADDR"))
        if address is not None and any(address in network for network in self.trusted_proxies):
            address = parse_ip(request.headers.get("X-Real-IP"))
        request.client_ip = str(address) if address is not None else None
        request.client_country_code = self.forced_location or country_code(address)
        return self.get_response(request)
