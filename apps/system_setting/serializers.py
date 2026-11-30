from rest_framework import serializers
from .models import AboutSystem, BankTransferInfo

class AboutSystemSerializer(serializers.ModelSerializer):
    class Meta:
        model = AboutSystem
        fields = "__all__"


class BankTransferInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = BankTransferInfo
        fields = ["bank_name", "account_name", "account_number", "iban", "instapay_address", "updated_at"]
