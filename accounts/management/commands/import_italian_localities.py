import csv
import re
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import ItalianLocality


DEFAULT_CSV = (
    settings.BASE_DIR / "static/site/db_spedizioni/db_comuni_cap_province/db_comuni_cap_province.csv"
)


class Command(BaseCommand):
    help = "Importa CAP, comuni/località e province italiane dal CSV Garda Informatica."

    def add_arguments(self, parser):
        parser.add_argument("csv_file", nargs="?", type=Path, default=DEFAULT_CSV)

    def handle(self, *args, **options):
        rows = set()
        try:
            with Path(options["csv_file"]).open(encoding="utf-8-sig", newline="") as source:
                reader = csv.DictReader(source, delimiter=";")
                columns = ("cap", "denominazione_ita", "denominazione_provincia")
                if not set(columns).issubset(reader.fieldnames or ()):
                    raise CommandError("Il CSV deve contenere cap, denominazione_ita e denominazione_provincia.")
                for row in reader:
                    postal_code, city, province = ((row[column] or "").strip() for column in columns)
                    if not re.fullmatch(r"[0-9]{5}", postal_code) or not (
                        0 < len(city) <= 100 and 0 < len(province) <= 100
                    ):
                        raise CommandError(f"CAP, località o provincia non validi alla riga {reader.line_num}.")
                    rows.add((postal_code, city, province))
        except (OSError, UnicodeError, csv.Error) as exc:
            raise CommandError(str(exc)) from exc

        with transaction.atomic():
            ItalianLocality.objects.bulk_create(
                [ItalianLocality(postal_code=cap, city=city, province=province)
                 for cap, city, province in sorted(rows)],
                batch_size=500,
                ignore_conflicts=True,
            )
        self.stdout.write(self.style.SUCCESS(f"{len(rows)} combinazioni CAP, località e provincia importate."))
