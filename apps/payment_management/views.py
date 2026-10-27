from rest_framework.views import APIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from apps.utils.helpers import success, error
from .models import Transaction
from .serializers import (
    TransactionSerializer,
    InitiatePaymentSerializer,
    VerifyPaymentSerializer
)
from .services.paymob_service import PaymobService


class InitiatePaymentView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = InitiatePaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                message="Invalid payment initiation data.",
                errors=serializer.errors,
                status_code=400
            )

        transaction = serializer.create_transaction(user=request.user)
        gateway = transaction.payment_gateway
        checkout_url = f"http://127.0.0.1:8000/api/payments/checkout-session/{transaction.transaction_id}/"
        paymob_data = None

        if gateway == 'paymob':
            try:
                paymob = PaymobService()
                paymob_currency = transaction.currency
                if not paymob_currency or str(paymob_currency).upper() == 'USD':
                    paymob_currency = 'EGP'

                paymob_res = paymob.initiate_checkout(
                    amount=transaction.amount,
                    merchant_order_id=transaction.transaction_id,
                    billing_data={
                        "email": request.user.email if (request.user and request.user.is_authenticated) else "customer@example.com"
                    },
                    currency=paymob_currency
                )
                checkout_url = paymob_res.get('checkout_url')
                paymob_data = paymob_res

                transaction.gateway_response = paymob_res
                transaction.save(update_fields=['gateway_response'])
            except Exception as e:
                return error(
                    message=f"Paymob initiation error: {str(e)}",
                    errors=None,
                    status_code=500
                )

        trx_serializer = TransactionSerializer(transaction, context={'request': request})

        return success(
            data={
                "transaction": trx_serializer.data,
                "checkout_url": checkout_url,
                "payment_gateway": gateway,
                "paymob_details": paymob_data
            },
            message=f"Payment initiated via {gateway.upper()}.",
            status_code=201
        )


class VerifyPaymentView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = VerifyPaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                message="Invalid payment verification data.",
                errors=serializer.errors,
                status_code=400
            )

        transaction = serializer.process_verification()
        trx_serializer = TransactionSerializer(transaction, context={'request': request})

        return success(
            data=trx_serializer.data,
            message=f"Transaction verified as {transaction.status.upper()}.",
            status_code=200
        )


class PaymentWebhookView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        payload = request.data
        obj = payload.get('obj', payload)

        # 1. Check Paymob specific webhook structure
        merchant_order_id = (
            payload.get('merchant_order_id') or
            obj.get('order', {}).get('merchant_order_id') or
            payload.get('transaction_id') or
            payload.get('tran_id') or
            payload.get('id')
        )

        event_status = (
            payload.get('success') or
            obj.get('success') or
            payload.get('status') or
            payload.get('event')
        )

        # 2. Verify Paymob HMAC if present
        paymob_service = PaymobService()
        if 'hmac' in payload or (isinstance(obj, dict) and 'hmac' in obj):
            if not paymob_service.verify_hmac(payload, paymob_service.hmac_secret):
                return error(message="Invalid HMAC signature.", errors=None, status_code=400)

        if not merchant_order_id:
            return error(message="Transaction reference missing in webhook payload.", errors=None, status_code=400)

        try:
            if str(merchant_order_id).startswith("TRX-"):
                transaction = Transaction.objects.get(transaction_id=merchant_order_id)
            else:
                transaction = Transaction.objects.get(id=merchant_order_id)
        except Transaction.DoesNotExist:
            return error(message="Transaction not found.", errors=None, status_code=404)

        if event_status in [True, 'true', 'successful', 'success', 'COMPLETED', 'payment_intent.succeeded']:
            transaction.mark_successful(response_data=payload)
        else:
            transaction.mark_failed(response_data=payload)

        return success(
            data={"transaction_id": transaction.transaction_id, "status": transaction.status},
            message="Webhook processed successfully.",
            status_code=200
        )


class TransactionListView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        if request.user and request.user.is_authenticated:
            transactions = Transaction.objects.filter(user=request.user)
        else:
            transactions = Transaction.objects.all()

        serializer = TransactionSerializer(transactions, many=True, context={'request': request})
        return success(
            data=serializer.data,
            message="Transactions retrieved successfully.",
            status_code=200
        )


class TransactionDetailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, trx_id):
        try:
            transaction = Transaction.objects.get(transaction_id=trx_id)
        except Transaction.DoesNotExist:
            return error(message="Transaction not found.", errors=None, status_code=404)

        serializer = TransactionSerializer(transaction, context={'request': request})
        return success(
            data=serializer.data,
            message="Transaction details retrieved successfully.",
            status_code=200
        )
