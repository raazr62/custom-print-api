from rest_framework.views import APIView
from rest_framework import status
from django.core.cache import cache
from django.views.decorators.cache import cache_page
from django.utils.decorators import method_decorator

from apps.utils.helpers import success, error
from .models import Page
from .serializers import PageSerializer


# Term and conditions
class PageView(APIView):
    permission_classes = []

    def get(self, request):
        try:
            page_type = request.query_params.get('type')
            pages = Page.objects.filter(status=True)
            if page_type:
                pages = pages.filter(type=page_type)
            serializer = PageSerializer(pages, many=True).data
            return success(data=serializer, message="Pages retrieved successfully.", status_code=status.HTTP_200_OK)
        except Exception as e:
            return error(data={}, message=str(e), status_code=status.HTTP_500_INTERNAL_SERVER_ERROR)