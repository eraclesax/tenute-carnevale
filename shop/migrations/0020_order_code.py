import secrets
import string

from django.db import migrations, models

import shop.models


def populate_order_codes(apps, schema_editor):
    """Assegna un codice distinto a ogni ordine già esistente."""
    orders = apps.get_model("shop", "Order").objects.using(schema_editor.connection.alias)
    alphabet = string.ascii_uppercase + string.digits
    assigned = set()
    for pk in orders.values_list("pk", flat=True).iterator():
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        while code in assigned:
            code = "".join(secrets.choice(alphabet) for _ in range(6))
        assigned.add(code)
        orders.filter(pk=pk).update(code=code)


class Migration(migrations.Migration):
    dependencies = [("shop", "0019_alter_order_email")]

    operations = [
        migrations.AddField(
            model_name="order",
            name="code",
            field=models.CharField("riferimento ordine", max_length=6, null=True, editable=False),
        ),
        migrations.RunPython(populate_order_codes, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="order",
            name="code",
            field=models.CharField(
                "riferimento ordine", max_length=6, unique=True,
                default=shop.models.generate_order_code, editable=False,
            ),
        ),
    ]
