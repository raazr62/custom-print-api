from django.urls import path
from .views import ProductsView, MockupsView, GenerateMockupView


urlpatterns = [
    path('products/', ProductsView.as_view(), name='products'),
    path('products/mockup/<int:product_id>/', MockupsView.as_view(), name='mockup-shapes'),
    path("products/generate-mockup/<int:psd_id>/", GenerateMockupView.as_view(), name="generate-mockup"),
]