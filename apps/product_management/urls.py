from django.urls import path
from .views import TopSellingProductsView

urlpatterns = [
    path('products/top-selling/', TopSellingProductsView.as_view(), name='product-top-selling'),
]