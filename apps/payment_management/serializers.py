from rest_framework import serializers
from apps.order_management.models import Order
from .models import Transaction


class TransactionSerializer(serializers.ModelSerializer):
    order_number = serializers.SerializerMethodField()

    class Meta:
        model = Transaction
        fields = [
            'id',
            'transaction_id',
            'order',
            'order_number',
            'user',
            'amount',
            'currency',
            'payment_gateway',
            'status',
            'gateway_response',
            'created_at',
            'updated_at'
        ]

    def get_order_number(self, obj):
        if obj.order:
            return obj.order.order_number
        return None


class InitiatePaymentSerializer(serializers.Serializer):
    order_id = serializers.CharField()
    payment_gateway = serializers.ChoiceField(
        choices=Transaction.GATEWAY_CHOICES,
        default='stripe'
    )
    currency = serializers.CharField(default='USD', max_length=10)

    def validate_order_id(self, value):
        try:
            if str(value).startswith("ORD-"):
                order = Order.objects.get(order_number=value)
            else:
                order = Order.objects.get(id=value)
        except Order.DoesNotExist:
            raise serializers.ValidationError("Order with this ID or Order Number does not exist.")
        return value

    def create_transaction(self, user=None):
        order_val = self.validated_data['order_id']
        if str(order_val).startswith("ORD-"):
            order = Order.objects.get(order_number=order_val)
        else:
            order = Order.objects.get(id=order_val)

        gateway = self.validated_data['payment_gateway']
        currency = self.validated_data.get('currency', 'USD')

        # Handle Cash on Delivery directly
        status = 'pending' if gateway == 'cash_on_delivery' else 'initiated'

        transaction = Transaction.objects.create(
            order=order,
            user=user if (user and user.is_authenticated) else order.user,
            amount=order.total_price,
            currency=currency,
            payment_gateway=gateway,
            status=status
        )

        return transaction


class VerifyPaymentSerializer(serializers.Serializer):
    transaction_id = serializers.CharField()
    status = serializers.ChoiceField(choices=['successful', 'failed', 'refunded'], default='successful')
    gateway_response = serializers.JSONField(required=False, allow_null=True)

    def validate_transaction_id(self, value):
        if not Transaction.objects.filter(transaction_id=value).exists():
            raise serializers.ValidationError("Transaction with this ID does not exist.")
        return value

    def process_verification(self):
        trx_id = self.validated_data['transaction_id']
        status_val = self.validated_data['status']
        response_data = self.validated_data.get('gateway_response')

        transaction = Transaction.objects.get(transaction_id=trx_id)
        if status_val == 'successful':
            transaction.mark_successful(response_data=response_data)
        else:
            transaction.mark_failed(response_data=response_data)

        return transaction
