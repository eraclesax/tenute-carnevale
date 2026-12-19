from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase, override_settings
from geoip2.errors import AddressNotFoundError

from .geoip import ClientGeoIPMiddleware, geoip_reader


@override_settings(FORCED_LOCATION=None, GEOIP_PATH="/tmp/geolite-test.mmdb", TRUSTED_PROXY_NETWORKS=("127.0.0.1/32", "::1/128"))
class ClientGeoIPTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = ClientGeoIPMiddleware(lambda request: request)
        geoip_reader.cache_clear()
        self.addCleanup(geoip_reader.cache_clear)

    @patch("config.geoip.GeoIP2")
    def test_only_trusted_peers_can_forward_the_ip_and_reader_is_reused(self, reader):
        reader.return_value.is_city = False
        lookup = reader.return_value.country_code
        lookup.side_effect = ["IT", "DK"]
        direct = self.middleware(self.factory.get("/", REMOTE_ADDR="8.8.8.8", HTTP_X_REAL_IP="1.1.1.1"))
        proxied = self.middleware(self.factory.get("/", REMOTE_ADDR="::1", HTTP_X_REAL_IP="2606:4700:4700::1111"))

        self.assertEqual((direct.client_ip, direct.client_country_code), ("8.8.8.8", "IT"))
        self.assertEqual((proxied.client_ip, proxied.client_country_code), ("2606:4700:4700::1111", "DK"))
        reader.assert_called_once_with(path="/tmp/geolite-test.mmdb")

    @patch("config.geoip.GeoIP2")
    def test_bad_header_and_private_ip_do_not_trigger_lookup(self, reader):
        bad = self.middleware(self.factory.get(
            "/", REMOTE_ADDR="127.0.0.1", HTTP_X_REAL_IP="8.8.8.8, 1.1.1.1", HTTP_X_FORWARDED_FOR="8.8.8.8",
        ))
        private = self.middleware(self.factory.get("/", REMOTE_ADDR="192.168.1.2"))

        self.assertIsNone(bad.client_ip)
        self.assertIsNone(bad.client_country_code)
        self.assertEqual(private.client_ip, "192.168.1.2")
        self.assertIsNone(private.client_country_code)
        reader.assert_not_called()

    @patch("config.geoip.GeoIP2")
    def test_ip_missing_from_database_leaves_country_unknown(self, reader):
        reader.return_value.is_city = False
        reader.return_value.country_code.side_effect = AddressNotFoundError("Unknown")
        request = self.middleware(self.factory.get("/", REMOTE_ADDR="1.1.1.1"))
        self.assertEqual(request.client_ip, "1.1.1.1")
        self.assertIsNone(request.client_country_code)

    @override_settings(FORCED_LOCATION=" de ")
    @patch("config.geoip.GeoIP2")
    def test_city_database_preserves_the_ip_location_when_pricing_is_forced(self, reader):
        reader.return_value.is_city = True
        reader.return_value.city.return_value = {
            "country_code": "IT", "region_name": "Basilicata", "region_code": "77",
        }
        middleware = ClientGeoIPMiddleware(lambda request: request)
        request = middleware(self.factory.get("/", REMOTE_ADDR="8.8.8.8"))
        self.assertEqual(request.client_ip, "8.8.8.8")
        self.assertEqual(request.client_country_code, "DE")
        self.assertEqual((request.client_ip_country_code, request.client_ip_region), ("IT", "Basilicata"))
        reader.return_value.city.assert_called_once_with("8.8.8.8")

    @patch("config.geoip.GeoIP2")
    def test_unreadable_geoip_record_leaves_location_empty(self, reader):
        reader.return_value.is_city = True
        reader.return_value.city.side_effect = ValueError("Invalid MMDB record")
        request = self.middleware(self.factory.get("/", REMOTE_ADDR="8.8.8.8"))
        self.assertEqual(request.client_ip, "8.8.8.8")
        self.assertIsNone(request.client_ip_country_code)
        self.assertIsNone(request.client_ip_region)
