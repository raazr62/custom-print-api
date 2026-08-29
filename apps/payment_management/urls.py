from django.urls import path
from .views import (
    InitiatePaymentView,
    VerifyPaymentView,
    PaymentWebhookView,
    TransactionListView,
    TransactionDetailView
)

urlpatterns = [
    path('payments/initiate/', InitiatePaymentView.as_view(), name='payment-initiate'),
    path('payments/verify/', VerifyPaymentView.as_view(), name='payment-verify'),
    path('payments/webhook/', PaymentWebhookView.as_view(), name='payment-webhook'),
    path('payments/transactions/', TransactionListView.as_view(), name='transaction-list'),
    path('payments/transactions/<str:trx_id>/', TransactionDetailView.as_view(), name='transaction-detail'),
]
