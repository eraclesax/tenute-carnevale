import json
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, override_settings


@override_settings(ECOPARCEL_API_TOKEN="test-token")
class EcoparcelQuoteTests(SimpleTestCase):
    args = ("IT", "DE", "--weight", "2.123", "--length", "30.010", "--width", "20", "--height", "15.001")

    @patch("product_packaging.ecoparcel.HTTPSConnection")
    def test_command_queries_live_rate_endpoint_without_creating_order(self, https):
        connection = https.return_value
        response = connection.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "currency": "EUR",
            "rates": [{
                "transportation_type": "door_to_door", "transportation_amount": "10",
                "vat_amount": "2.20", "amount": "12.20", "delivery_time": 72,
            }],
        }).encode()

        output = StringIO()
        call_command("ecoparcel_quote", *self.args, stdout=output)
        https.assert_called_once_with("www.ecoparcel.eu", timeout=5)
        connection.request.assert_called_once_with(
            "GET",
            "/api/shipping_price/options/?country_from=IT&country_to=DE&package_type=parcel"
            "&weight=2.13&length=30.01&width=20&height=15.01",
            headers={"Authorization": "Token test-token", "Accept": "application/json"},
        )
        self.assertIn("12.20 EUR (netto 10.00, IVA 2.20) · 72 h", output.getvalue())

    @patch("product_packaging.ecoparcel.HTTPSConnection")
    def test_command_reports_authentication_failure_without_showing_token(self, https):
        https.return_value.getresponse.return_value.status = 403
        with self.assertRaisesRegex(CommandError, "HTTP 403") as error:
            call_command("ecoparcel_quote", *self.args)
        self.assertNotIn("test-token", str(error.exception))
