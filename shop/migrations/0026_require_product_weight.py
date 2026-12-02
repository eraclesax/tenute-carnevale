from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('shop', '0025_split_order_shipments')]

    operations = [
        migrations.AlterField(
            model_name="product",
            name="shipping_weight_kg",
            field=models.DecimalField(
                "peso indicativo di spedizione in kg", max_digits=8, decimal_places=3,
                default=0, validators=[MinValueValidator(0)],
            ),
            preserve_default=False,
        ),
    ]
