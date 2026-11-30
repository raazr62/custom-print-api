import apps.payment_management.models
import django.core.validators
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("payment_management", "0002_alter_transaction_payment_gateway"),
    ]

    operations = [
        migrations.AlterField(
            model_name="transaction",
            name="payment_gateway",
            field=models.CharField(
                choices=[
                    ("paymob", "Paymob"),
                    ("instapay", "InstaPay / bank transfer"),
                    ("stripe", "Stripe"),
                    ("sslcommerz", "SSLCommerz"),
                    ("bkash", "bKash"),
                    ("paypal", "PayPal"),
                    ("shurjopay", "Shurjopay"),
                    ("cash_on_delivery", "Cash on Delivery"),
                ],
                default="stripe",
                max_length=50,
            ),
        ),
        migrations.AddField(
            model_name="transaction",
            name="gateway_order_id",
            field=models.CharField(blank=True, db_index=True, default="", max_length=64),
        ),
        migrations.AddField(
            model_name="transaction",
            name="transfer_reference",
            field=models.CharField(blank=True, default="", max_length=100, verbose_name="Transaction number"),
        ),
        migrations.AddField(
            model_name="transaction",
            name="transfer_screenshot",
            field=models.ImageField(
                blank=True,
                upload_to=apps.payment_management.models.transfer_proof_path,
                validators=[django.core.validators.FileExtensionValidator(["jpg", "jpeg", "png", "webp"])],
                verbose_name="Transfer screenshot",
            ),
        ),
    ]
