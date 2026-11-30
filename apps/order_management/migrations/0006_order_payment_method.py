from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("order_management", "0005_shipping_rates"),
    ]

    operations = [
        migrations.AddField(
            model_name="order",
            name="payment_method",
            field=models.CharField(
                blank=True,
                choices=[("paymob", "Card (Paymob)"), ("instapay", "InstaPay / bank transfer")],
                default="",
                max_length=20,
            ),
        ),
    ]
