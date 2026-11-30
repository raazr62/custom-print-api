from apps.system_setting.models import AboutSystem, BankTransferInfo
from rest_framework.views import APIView
from apps.system_setting.serializers import AboutSystemSerializer, BankTransferInfoSerializer
from apps.utils.helpers import success, error
# Create your views here.   

class AboutSystemAPIView(APIView):
    permission_classes = []
    def get(self, request):

        about_system = AboutSystem.objects.first()
   
        if about_system:
            serializer = AboutSystemSerializer(about_system)
            return success(serializer.data, "About system retrieved successfully.",200)
        return error(message="About system not found.", errors=None, status_code=404)


class BankTransferInfoAPIView(APIView):
    """GET /api/bank-info/ -> bank details for "Instapay / transfer" payments at checkout (public)."""
    permission_classes = []
    authentication_classes = []

    def get(self, request):
        info = BankTransferInfo.get_solo()
        if not info:
            return error(message="Bank details are not set up yet.", errors=None, status_code=404)
        return success(BankTransferInfoSerializer(info).data, "Bank details retrieved successfully.", 200)
