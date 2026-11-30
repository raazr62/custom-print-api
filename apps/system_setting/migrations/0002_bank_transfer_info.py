from django.db import migrations, models


def create_current_details(apps, schema_editor):
    # The details the checkout page had hard-coded
    BankTransferInfo = apps.get_model("system_setting", "BankTransferInfo")
    BankTransferInfo.objects.get_or_create(
        pk=1,
        defaults={"bank_name": "QNB", "account_name": "theGillery", "account_number": "2031145324500"},
    )


class Migration(migrations.Migration):

    dependencies = [
        ("system_setting", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="BankTransferInfo",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("bank_name", models.CharField(help_text="e.g. QNB", max_length=100)),
                ("account_name", models.CharField(help_text="Name on the account", max_length=150)),
                ("account_number", models.CharField(max_length=50)),
                ("iban", models.CharField(blank=True, help_text="Optional", max_length=50, verbose_name="IBAN")),
                ("instapay_address", models.CharField(blank=True, help_text="Optional, e.g. giftkhana@instapay", max_length=100, verbose_name="InstaPay address")),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "verbose_name": "Bank transfer info",
                "verbose_name_plural": "Bank transfer info",
            },
        ),
        migrations.RunPython(create_current_details, migrations.RunPython.noop),
    ]
