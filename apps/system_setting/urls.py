from django.urls import path
from django.conf.urls.static import static
from project import settings

from .views import (
    AboutSystemAPIView,
    BankTransferInfoAPIView,
)

urlpatterns = [
    path("about-system/", AboutSystemAPIView.as_view(), name="about_system"),
    path("bank-info/", BankTransferInfoAPIView.as_view(), name="bank_info"),
]

