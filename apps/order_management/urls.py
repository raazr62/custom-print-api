from django.urls import path
from .views import (
    CartView,
    AddToCartView,
    CartItemDetailView,
    CheckoutView,
    OrderListView,
    OrderDetailView,
    TrackOrderView,
)

urlpatterns = [
    path('cart/', CartView.as_view(), name='cart-detail'),
    path('cart/add/', AddToCartView.as_view(), name='cart-add'),
    path('cart/items/<int:item_id>/', CartItemDetailView.as_view(), name='cart-item-detail'),
    path('orders/checkout/', CheckoutView.as_view(), name='order-checkout'),
    path('orders/track/<str:order_number>/', TrackOrderView.as_view(), name='order-track'),
    path('orders/', OrderListView.as_view(), name='order-list'),
    path('orders/<str:order_id>/', OrderDetailView.as_view(), name='order-detail'),
]
