from django.urls import path
from .views import ProductsView, PSDsView, MockupsView, GenerateMockupView, PreviewPSDView


urlpatterns = [
    path('products/', ProductsView.as_view(), name='products'),
    path('products/<int:product_id>/', PSDsView.as_view(), name='psds'),
    path("products/preview-psd/<int:product_id>/", PreviewPSDView.as_view(), name="preview-psd"),
    
    
    path("products/generate-mockup/<int:psd_id>/", GenerateMockupView.as_view(), name="generate-mockup"),
    path('products/mockup/<int:product_id>/', MockupsView.as_view(), name='mockup-shapes'),

]