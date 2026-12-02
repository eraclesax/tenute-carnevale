from django.db import migrations
from django.db.models import Count


def keep_single_shipment_tracking(apps, schema_editor):
    """Copia il tracking delle spedizioni singole nel campo dell’ordine quando è vuoto."""
    Order = apps.get_model("shop", "Order")
    Shipment = apps.get_model("shop", "OrderShipment")
    alias = schema_editor.connection.alias
    orders = Order.objects.using(alias).filter(tracking_number="").annotate(
        shipment_count=Count("shipments"),
    ).filter(shipment_count=1)
    shipments = Shipment.objects.using(alias).filter(order_id__in=orders.values("pk")).exclude(tracking_number="")
    for order_id, tracking_number in shipments.values_list("order_id", "tracking_number").iterator():
        Order.objects.using(alias).filter(pk=order_id).update(tracking_number=tracking_number)


class Migration(migrations.Migration):
    dependencies = [("shop", "0026_require_product_weight")]

    operations = [
        migrations.RunPython(keep_single_shipment_tracking, migrations.RunPython.noop),
        migrations.RemoveField(model_name="orderpackage", name="shipment"),
        migrations.DeleteModel(name="OrderShipment"),
    ]
