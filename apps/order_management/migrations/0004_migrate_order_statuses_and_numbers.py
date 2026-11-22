import secrets

from django.db import migrations

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
STATUS_MAP = {"pending": "pending_payment", "completed": "delivered"}


def new_code(taken):
    while True:
        code = "".join(secrets.choice(ALPHABET) for _ in range(6))
        if any(c.isalpha() for c in code) and any(c.isdigit() for c in code) and code not in taken:
            taken.add(code)
            return code


def forwards(apps, schema_editor):
    Order = apps.get_model("order_management", "Order")
    OrderStatusHistory = apps.get_model("order_management", "OrderStatusHistory")

    taken = set(Order.objects.values_list("order_number", flat=True))
    for order in Order.objects.all():
        fields = []
        new_status = STATUS_MAP.get(order.status)
        if new_status:
            order.status = new_status
            fields.append("status")
        # Old 'ORD-XXXXXXXX' numbers become the new 6-character format.
        if order.order_number.startswith("ORD-"):
            order.order_number = new_code(taken)
            fields.append("order_number")
        if fields:
            # .update() keeps updated_at untouched (it is used as the status date below).
            Order.objects.filter(pk=order.pk).update(**{f: getattr(order, f) for f in fields})

        if not OrderStatusHistory.objects.filter(order_id=order.pk).exists():
            entry = OrderStatusHistory.objects.create(
                order_id=order.pk, status=order.status, note="Status before order tracking was introduced"
            )
            # auto_now_add ignores passed values, so set the real date afterwards.
            OrderStatusHistory.objects.filter(pk=entry.pk).update(
                created_at=order.updated_at if order.status != "pending_payment" else order.created_at
            )


def backwards(apps, schema_editor):
    Order = apps.get_model("order_management", "Order")
    reverse = {"pending_payment": "pending", "out_for_delivery": "processing", "delivered": "completed"}
    for old, new in reverse.items():
        Order.objects.filter(status=old).update(status=new)


class Migration(migrations.Migration):

    dependencies = [
        ("order_management", "0003_order_lifecycle"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
