from django.core.management.base import BaseCommand, CommandError

from product_packaging.ecoparcel import EcoparcelError, shipping_options


class Command(BaseCommand):
    help = "Richiede un preventivo Ecoparcel per un collo, senza prenotarlo."

    def add_arguments(self, parser):
        parser.add_argument("country_from")
        parser.add_argument("country_to")
        parser.add_argument("--weight", required=True, help="Peso complessivo del collo in kg")
        parser.add_argument("--length", required=True, help="Lunghezza in cm")
        parser.add_argument("--width", required=True, help="Larghezza in cm")
        parser.add_argument("--height", required=True, help="Altezza in cm")
        parser.add_argument("--package-type", choices=("parcel", "pallet"), default="parcel")

    def handle(self, *args, **options):
        try:
            quote = shipping_options(
                options["country_from"], options["country_to"],
                weight=options["weight"], length=options["length"], width=options["width"],
                height=options["height"], package_type=options["package_type"],
            )
        except EcoparcelError as exc:
            raise CommandError(str(exc)) from exc

        if not quote.rates:
            self.stdout.write("Nessuna tariffa disponibile.")
        for rate in quote.rates:
            self.stdout.write(
                f"{rate.transportation_type}: {rate.total:.2f} {quote.currency} "
                f"(netto {rate.net:.2f}, IVA {rate.vat:.2f}) · {rate.delivery_hours} h"
            )
