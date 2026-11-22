from django.urls import path
from .views import TopSellingProductsView, WishlistView, WishlistItemView

urlpatterns = [
    path('products/top-selling/', TopSellingProductsView.as_view(), name='product-top-selling'),
    path('wishlist/', WishlistView.as_view(), name='wishlist'),
    path('wishlist/<int:product_id>/', WishlistItemView.as_view(), name='wishlist-item'),
]
