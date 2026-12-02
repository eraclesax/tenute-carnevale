import json
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from math import ceil
from pathlib import Path
from statistics import median
from time import monotonic, sleep
from uuid import uuid4

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from product_packaging.ecoparcel import EcoparcelError, benchmark_request


class Command(BaseCommand):
    help = "Misura i tempi di autenticazione, creazione e aggiornamento di bozze Ecoparcel non pagate."

    def add_arguments(self, parser):
        parser.add_argument("scenario", type=Path, help="File JSON con mittente, destinatario e collo campione")
        parser.add_argument("--samples", type=int, default=3, help="Ripetizioni per numero di colli")
        parser.add_argument("--parcels", type=int, nargs="+", default=[1, 2, 4], help="Numeri di colli da provare")

    def handle(self, *args, **options):
        token = settings.ECOPARCEL_API_TOKEN
        if not token:
            raise CommandError("Configura ECOPARCEL_API_TOKEN nell’ambiente.")
        counts = list(dict.fromkeys(options["parcels"]))
        samples = options["samples"]
        if not 1 <= samples <= 20 or not counts or any(not 1 <= count <= 20 for count in counts):
            raise CommandError("Ripetizioni e numero di colli devono essere compresi tra 1 e 20.")
        try:
            scenario = Path(options["scenario"]).read_text(encoding="utf-8")
            data = json.loads(scenario)
            shipper, consignee, parcel = (data[key] for key in ("shipper_details", "consignee_details", "parcel"))
            for address in (shipper, consignee):
                for key in ("country", "contact_name", "address", "city", "postcode", "phone", "email_address"):
                    if not isinstance(address[key], str) or not address[key].strip():
                        raise ValueError
            for key in ("description", "width", "height", "length", "weight", "value"):
                if not parcel[key]:
                    raise ValueError
        except (OSError, KeyError, TypeError, ValueError):
            raise CommandError("Scenario JSON non valido. Usa il formato documentato nel README.") from None

        durations = defaultdict(list)
        next_request_at = monotonic()

        def request(stage, count, method, path, authorization, **kwargs):
            """Rispetta il limite API e misura il tempo della richiesta, escludendo la pausa."""
            nonlocal next_request_at
            sleep(max(0, next_request_at - monotonic()))
            start = monotonic()
            next_request_at = start + 2.2
            result = benchmark_request(method, path, authorization, **kwargs)
            durations[stage, count].append(monotonic() - start)
            return result

        try:
            authentication = request("Autenticazione", 0, "POST", "/api/access/", f"Token {token}", expected=(200,))
            access = authentication["access"]
            if not isinstance(access, str) or not access or not access.isascii() or any(ch.isspace() for ch in access):
                raise ValueError
        except (EcoparcelError, KeyError, TypeError, ValueError):
            raise CommandError("Autenticazione Ecoparcel non riuscita.") from None

        authorization = f"Bearer {access}"
        failures = 0
        for count in counts:
            for _ in range(samples):
                reference = f"TC-BENCH-{uuid4().hex[:16]}"
                parcels = [parcel] * count
                order_id = None
                try:
                    result = request("Creazione", count, "POST", "/api/order/", authorization, expected=(201,), body={
                        "confirm_and_pay": False,
                        "orders": [{
                            "shipper_details": shipper, "consignee_details": consignee, "parcels": parcels,
                            "transportation_type": "door_to_door", "package_type": "parcel",
                            "customer_reference": reference,
                        }],
                    })
                    draft = result["orders"][0]
                    if not isinstance(draft["id"], str) or not re.fullmatch(r"[A-Za-z0-9]{6,12}", draft["id"]):
                        raise ValueError("ID bozza inatteso.")
                    order_id = draft["id"]
                    self.draft_price(draft)
                    updated = request("Aggiornamento", count, "PUT", f"/api/order/{order_id}/", authorization,
                                      expected=(200,), body={"confirm_and_pay": False, "parcels": parcels})
                    price = self.draft_price(updated)
                    self.stdout.write(f"{count} colli · bozza {order_id} · totale Ecoparcel {price:.2f}")
                except EcoparcelError as exc:
                    failures += 1
                    self.stderr.write(f"{reference}: {exc}")
                    if order_id is None:
                        self.stderr.write("Se la richiesta è scaduta, cerca questo riferimento nel portale.")
                except (KeyError, IndexError, TypeError, ValueError, InvalidOperation):
                    failures += 1
                    self.stderr.write(f"{reference}: risposta bozza inattesa.")
                finally:
                    if order_id:
                        try:
                            request("Eliminazione", count, "DELETE", f"/api/order/{order_id}/", authorization,
                                    expected=(204, 404))
                        except EcoparcelError as exc:
                            failures += 1
                            self.stderr.write(f"Pulizia non riuscita per la bozza {order_id} ({reference}): {exc}")

        self.stdout.write("Tempi per operazione · secondi")
        for (stage, count), values in durations.items():
            ordered = sorted(values)
            label = f"{stage} ({count} colli)" if count else stage
            self.stdout.write(
                f"{label} · n={len(values)} · mediana {median(values):.3f} · "
                f"p95 {ordered[ceil(.95 * len(values)) - 1]:.3f} · max {max(values):.3f}"
            )
        if failures:
            raise CommandError(f"Benchmark completato con {failures} errori. Controlla i riferimenti sopra.")

    def draft_price(self, draft):
        """Restituisce il totale di una bozza valida e ancora non pagata."""
        if draft["status"] != "TEMP" or draft["paid"] is not False:
            raise EcoparcelError("L’API non ha restituito una bozza TEMP non pagata.")
        if draft.get("warnings"):
            raise EcoparcelError("Ecoparcel ha restituito avvisi sulla bozza. Verifica la tratta e i colli.")
        price = Decimal(str(draft["total_price"]))
        if not price.is_finite() or price <= 0:
            raise ValueError("Totale bozza mancante o non valido.")
        return price
