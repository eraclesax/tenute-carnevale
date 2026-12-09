import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.forms import inlineformset_factory
from django.test import SimpleTestCase, TestCase, override_settings

from product_packaging.ecoparcel import EcoparcelError
from product_packaging.models import ServizioSpedizione, TariffaSpedizione, ZonaSpedizione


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
        https.return_value.getresponse.return_value.read.return_value = b'{"error":"forbidden"}'
        with self.assertRaisesRegex(CommandError, "HTTP 403") as error:
            call_command("ecoparcel_quote", *self.args)
        self.assertNotIn("test-token", str(error.exception))


@override_settings(ECOPARCEL_API_TOKEN="test-token")
class EcoparcelBenchmarkTests(SimpleTestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.scenario = Path(directory.name) / "scenario.json"
        address = {
            "country": "IT", "contact_name": "Test", "address": "Via Roma 1", "city": "Barile",
            "postcode": "85022", "phone": "+390972123456", "email_address": "test@example.com",
        }
        self.scenario.write_text(json.dumps({
            "shipper_details": address, "consignee_details": address,
            "parcel": {"description": "Cartone", "width": 20, "height": 15, "length": 30, "weight": 2, "value": 10},
        }), encoding="utf-8")
        self.draft = {"id": "TEST01", "status": "TEMP", "paid": False, "total_price": "12.20"}

    @override_settings(ECOPARCEL_API_TOKEN="")
    @patch("product_packaging.management.commands.ecoparcel_benchmark.benchmark_request")
    def test_validate_only_reports_scenario_errors_without_calling_api(self, request):
        output = StringIO()
        call_command("ecoparcel_benchmark", str(self.scenario), "--validate-only", stdout=output)
        self.assertIn("Scenario valido", output.getvalue())

        data = json.loads(self.scenario.read_text())
        data["parcel"].pop("weight")
        self.scenario.write_text(json.dumps(data))
        with self.assertRaisesRegex(CommandError, r"parcel\.weight"):
            call_command("ecoparcel_benchmark", str(self.scenario), "--validate-only")
        self.scenario.write_text("{\n  invalid")
        with self.assertRaisesRegex(CommandError, "riga 2, colonna 3"):
            call_command("ecoparcel_benchmark", str(self.scenario), "--validate-only")
        self.scenario.unlink()
        with self.assertRaisesRegex(CommandError, "File scenario non trovato"):
            call_command("ecoparcel_benchmark", str(self.scenario), "--validate-only")
        request.assert_not_called()

    @patch("product_packaging.management.commands.ecoparcel_benchmark.sleep")
    @patch("product_packaging.management.commands.ecoparcel_benchmark.benchmark_request")
    def test_benchmark_measures_one_multicollo_draft_and_deletes_it(self, request, sleep):
        request.side_effect = [{"access": "mock-jwt"}, {"orders": [self.draft]}, self.draft, None]
        output = StringIO()
        call_command(
            "ecoparcel_benchmark", str(self.scenario), "--samples", "1", "--parcels", "2",
            "--transportation-type", "locker_to_door", stdout=output,
        )
        auth, create, update, delete = request.call_args_list
        self.assertEqual(auth.args, ("POST", "/api/access/", "Token test-token"))
        self.assertEqual(create.args, ("POST", "/api/order/", "Bearer mock-jwt"))
        self.assertIs(create.kwargs["body"]["confirm_and_pay"], False)
        self.assertEqual(create.kwargs["body"]["orders"][0]["transportation_type"], "locker_to_door")
        self.assertEqual(len(create.kwargs["body"]["orders"][0]["parcels"]), 2)
        self.assertIs(update.kwargs["body"]["confirm_and_pay"], False)
        self.assertEqual(delete.args[:2], ("DELETE", "/api/order/TEST01/"))
        self.assertIn("Aggiornamento (2 colli)", output.getvalue())
        self.assertIn("p95", output.getvalue())

    @patch("product_packaging.management.commands.ecoparcel_benchmark.sleep")
    @patch("product_packaging.management.commands.ecoparcel_benchmark.benchmark_request")
    def test_benchmark_cleans_up_even_if_update_fails(self, request, sleep):
        request.side_effect = [
            {"access": "mock-jwt"}, {"orders": [self.draft]}, EcoparcelError("Timeout"), None,
        ]
        with self.assertRaisesRegex(CommandError, "1 errori"):
            call_command(
                "ecoparcel_benchmark", str(self.scenario), "--samples", "1", "--parcels", "1",
                stdout=StringIO(), stderr=StringIO(),
            )
        self.assertEqual(request.call_args.args[:2], ("DELETE", "/api/order/TEST01/"))


class ShippingTariffTests(TestCase):
    def test_inline_requires_amount_only_for_manual_service(self):
        zone = ZonaSpedizione.objects.create(nome="Estero")
        formset = inlineformset_factory(ServizioSpedizione, TariffaSpedizione, fields=("zona", "formula_importo"))
        data = {"tariffe-TOTAL_FORMS": "1", "tariffe-INITIAL_FORMS": "0", "tariffe-0-zona": str(zone.pk)}
        service = ServizioSpedizione(corriere="Corriere", nome="Standard")
        manual = formset(data, instance=service)
        self.assertFalse(manual.is_valid())
        self.assertIn("formula_importo", manual.forms[0].errors)

        service.ecoparcel_live_rates = True
        live = formset(data, instance=service)
        self.assertTrue(live.is_valid(), live.errors)
        service.save()
        self.assertEqual(live.save()[0].formula_importo, "")


    def test_inline_rejects_unsupported_formula_and_inverted_range(self):
        zone = ZonaSpedizione.objects.create(nome="Italia")
        formset = inlineformset_factory(
            ServizioSpedizione, TariffaSpedizione,
            fields=("zona", "formula_importo", "pesovolumetrico_min", "pesovolumetrico_max"),
        )
        service = ServizioSpedizione(corriere="Corriere", nome="Standard")
        data = {
            "tariffe-TOTAL_FORMS": "1", "tariffe-INITIAL_FORMS": "0", "tariffe-0-zona": str(zone.pk),
            "tariffe-0-pesovolumetrico_min": "2", "tariffe-0-pesovolumetrico_max": "1",
        }
        for formula in ("p ** 2", "abs(p)", "peso + 1", "1 / 0", "-1"):
            with self.subTest(formula=formula):
                inline = formset({**data, "tariffe-0-formula_importo": formula}, instance=service)
                self.assertFalse(inline.is_valid())
                self.assertIn("formula_importo", inline.forms[0].errors)
                self.assertIn("pesovolumetrico_max", inline.forms[0].errors)


class ShippingZonePostcodeTests(TestCase):
    def test_zone_admin_combines_pasted_codes_with_uploaded_text(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from .admin import ZonaSpedizioneForm

        form = ZonaSpedizioneForm(
            {"nome": "Zone speciali", "cap_inclusi": "00100; SW1A 1AA"},
            {"cap_inclusi_file": SimpleUploadedFile("cap.txt", b"00100\n85022\n")},
        )
        self.assertTrue(form.is_valid(), form.errors)
        zone = form.save()
        zone.refresh_from_db()
        self.assertEqual(zone.cap_inclusi, "00100\n85022\nSW1A1AA")
        self.assertTrue(zone.covers_postcode("sw1a 1aa"))
        self.assertFalse(zone.covers_postcode("0100"))

    def test_zone_requires_inclusion_or_exclusion_but_not_both(self):
        from .admin import ZonaSpedizioneForm

        form = ZonaSpedizioneForm({"nome": "Zona", "cap_inclusi": "00100", "cap_esclusi": "85022"})
        self.assertFalse(form.is_valid())
        self.assertIn("cap_esclusi", form.errors)
