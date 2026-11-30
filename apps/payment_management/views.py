from rest_framework.views import APIView
import logging

from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from apps.utils.helpers import success, error
from apps.order_management.models import Order
from .models import Transaction
from .serializers import (
    TransactionSerializer,
    InitiatePaymentSerializer,
    VerifyPaymentSerializer
)
from .services.paymob_service import PaymobService

logger = logging.getLogger(__name__)


class InitiatePaymentView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = InitiatePaymentSerializer(data=request.data, context={'request': request})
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
                # Paymob's webhook refers to the payment by its own order id
                transaction.gateway_order_id = str(paymob_res.get('paymob_order_id') or '')
                transaction.save(update_fields=['gateway_response', 'gateway_order_id'])
                if transaction.order:
                    Order.objects.filter(pk=transaction.order_id).update(payment_method=Order.PaymentMethod.PAYMOB)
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
    """Manual payment status change, for admins only (customers' payments are confirmed by the Paymob webhook)."""
    permission_classes = [IsAdminUser]

    def post(self, request):
        serializer = VerifyPaymentSerializer(data=request.data)
        if not serializer.is_valid():
            return error(
                message="Invalid payment verification data.",
                errors=serializer.errors,
                status_code=400
            )

        transaction = serializer.process_verification(changed_by=request.user)
        trx_serializer = TransactionSerializer(transaction, context={'request': request})

        return success(
            data=trx_serializer.data,
            message=f"Transaction verified as {transaction.status.upper()}.",
            status_code=200
        )


def find_paymob_transaction(obj):
    """The Paymob payment a callback is about: by our TRX- reference, else by Paymob's order id."""
    paymob_order = obj.get("order") if isinstance(obj, dict) else None
    paymob_transactions = Transaction.objects.filter(payment_gateway="paymob")

    merchant_ref = paymob_order.get("merchant_order_id") if isinstance(paymob_order, dict) else None
    if merchant_ref:
        found = paymob_transactions.filter(transaction_id=str(merchant_ref)).first()
        if found:
            return found

    paymob_order_id = paymob_order.get("id") if isinstance(paymob_order, dict) else paymob_order
    if paymob_order_id:
        paymob_order_id = str(paymob_order_id)
        return (
            paymob_transactions.filter(gateway_order_id=paymob_order_id).order_by("-created_at").first()
            # payments started before gateway_order_id was stored
            or paymob_transactions.filter(gateway_response__paymob_order_id=paymob_order_id).order_by("-created_at").first()
        )
    return None


def apply_paymob_result(transaction, obj, payload):
    """Update the payment (and so the order) from a verified Paymob callback. Returns what happened."""
    if transaction.status == "successful":
        return "already_paid"  # duplicate callbacks, or a later refund/void notice: never undo a payment here
    if obj.get("pending") is True and obj.get("success") is not True:
        return "pending"
    if obj.get("success") is True:
        try:
            paid_cents = int(obj.get("amount_cents"))
        except (TypeError, ValueError):
            paid_cents = None
        if paid_cents != PaymobService.to_cents(transaction.amount):
            logger.warning(
                "Paymob amount mismatch for %s: paid %s cents, expected %s",
                transaction.transaction_id, obj.get("amount_cents"), PaymobService.to_cents(transaction.amount),
            )
            transaction.mark_failed(response_data=payload)
            return "amount_mismatch"
        transaction.mark_successful(response_data=payload, note="Paid by card (Paymob)")
        return "successful"
    transaction.mark_failed(response_data=payload)
    return "failed"


class PaymentWebhookView(APIView):
    """
    Paymob "transaction processed" callback (POST, JSON body, ?hmac=... in the URL).
    Only a callback with a valid HMAC can change a payment; a successful payment moves
    the order from "Awaiting payment" to "Processing".
    """
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        payload = request.data if isinstance(request.data, dict) else {}
        obj = payload.get("obj") if isinstance(payload.get("obj"), dict) else payload

        callback_type = payload.get("type")
        if callback_type and callback_type != "TRANSACTION":
            return success(data=None, message=f"{callback_type} callback ignored.", status_code=200)

        paymob = PaymobService()
        received_hmac = request.query_params.get("hmac") or payload.get("hmac") or obj.get("hmac")
        if not paymob.verify_hmac(payload, paymob.hmac_secret, received_hmac=received_hmac):
            logger.warning("Rejected Paymob callback with a missing or invalid HMAC.")
            return error(message="Invalid HMAC signature.", errors=None, status_code=403)

        transaction = find_paymob_transaction(obj)
        if not transaction:
            logger.warning("Paymob callback for an unknown payment: order %s", obj.get("order"))
            return error(message="Transaction not found.", errors=None, status_code=404)

        result = apply_paymob_result(transaction, obj, payload)
        transaction.refresh_from_db()
        return success(
            data={"transaction_id": transaction.transaction_id, "status": transaction.status, "result": result},
            message="Webhook processed successfully.",
            status_code=200
        )


class TransactionListView(APIView):
    """The signed-in customer's own payments."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        transactions = Transaction.objects.filter(user=request.user)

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

        # A customer's payment is visible to that customer (and staff) only
        user = request.user
        if transaction.user_id and not (user and user.is_authenticated and (user.pk == transaction.user_id or user.is_staff)):
            return error(message="Transaction not found.", errors=None, status_code=404)

        serializer = TransactionSerializer(transaction, context={'request': request})
        return success(
            data=serializer.data,
            message="Transaction details retrieved successfully.",
            status_code=200
        )
