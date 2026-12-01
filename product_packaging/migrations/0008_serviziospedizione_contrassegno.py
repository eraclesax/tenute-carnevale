from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("packaging", "0007_remove_confezione_prodotto_confezione_capacita_and_more")]

    operations = [
        migrations.AddField(
            model_name="serviziospedizione",
            name="permette_contrassegno",
            field=models.BooleanField("Permette pagamento in contrassegno", default=False),
        ),
        migrations.AddField(
            model_name="serviziospedizione",
            name="contrassegno_quota_fissa",
            field=models.DecimalField("quota fissa contrassegno (EUR)", max_digits=10, decimal_places=2, default=0, validators=[MinValueValidator(0)]),
        ),
        migrations.AddField(
            model_name="serviziospedizione",
            name="contrassegno_percentuale",
            field=models.DecimalField("quota percentuale contrassegno (%)", max_digits=4, decimal_places=2, default=0, validators=[MinValueValidator(0), MaxValueValidator(Decimal("99.99"))], help_text="Inserisci 2,50 per indicare il 2,50%."),
        ),
        migrations.AddConstraint(
            model_name="serviziospedizione",
            constraint=models.CheckConstraint(
                condition=models.Q(contrassegno_quota_fissa__gte=0, contrassegno_percentuale__gte=0, contrassegno_percentuale__lt=100),
                name="servizio_quote_contrassegno_valide",
            ),
        ),
    ]
