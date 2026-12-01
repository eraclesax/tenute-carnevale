from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("shop", "0020_order_code")]

    operations = [
        migrations.AddField(
            model_name="order",
            name="packing_cost",
            field=models.DecimalField("costo confezionamento", max_digits=14, decimal_places=2, null=True, blank=True),
        ),
        migrations.AddField(
            model_name="order",
            name="payment_fee",
            field=models.DecimalField("supplemento contrassegno", max_digits=20, decimal_places=2, default=0),
        ),
        migrations.AddField(
            model_name="ordersettings",
            name="round_checkout_costs",
            field=models.BooleanField("Arrotondare costi di spedizione, confezionamento, contrassegno", default=False),
        ),
    ]
