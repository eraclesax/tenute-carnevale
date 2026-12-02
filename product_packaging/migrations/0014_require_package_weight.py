from django.core.validators import MinValueValidator
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('packaging', '0013_split_order_shipments')]

    operations = [
        migrations.AlterField(
            model_name="confezione",
            name="peso",
            field=models.DecimalField(
                "peso in kg", max_digits=8, decimal_places=3,
                default=0, validators=[MinValueValidator(0)],
            ),
            preserve_default=False,
        ),
    ]
