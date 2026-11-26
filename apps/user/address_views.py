"""
Saved delivery addresses of the signed-in customer.

GET    /api/addresses/                 -> the user's addresses, default first
POST   /api/addresses/                 -> add one (the first one becomes the default)
GET    /api/addresses/<id>/            -> one address
PATCH  /api/addresses/<id>/            -> edit (PUT works too; both are partial)
DELETE /api/addresses/<id>/            -> remove (the newest remaining one becomes the default)
POST   /api/addresses/<id>/default/    -> make it the default
GET    /api/delivery-areas/            -> regions and their areas (public)

Customers only see and change their own addresses: anyone else's id is a 404.
"""
from django.db import transaction
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from apps.utils.helpers import error, success

from .delivery_areas import delivery_areas_payload
from .models import Address
from .serializers import AddressSerializer


def _make_default(user, address):
    with transaction.atomic():
        Address.objects.filter(user=user, is_default=True).exclude(pk=address.pk).update(is_default=False)
        if not address.is_default:
            address.is_default = True
            address.save(update_fields=["is_default", "updated_at"])


def _list(user):
    return AddressSerializer(Address.objects.filter(user=user), many=True).data


class AddressListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return success(data=_list(request.user), message="Addresses retrieved successfully.")

    def post(self, request):
        user = request.user
        if Address.objects.filter(user=user).count() >= Address.MAX_PER_USER:
            return error(
                message=f"You can save up to {Address.MAX_PER_USER} addresses. Remove one to add another.",
                errors={"non_field_errors": ["Address limit reached."]},
            )
        serializer = AddressSerializer(data=request.data)
        if not serializer.is_valid():
            return error(message="Please check the address.", errors=serializer.errors)

        wants_default = serializer.validated_data.pop("is_default", False)
        with transaction.atomic():
            address = serializer.save(user=user, is_default=False)
            if wants_default or not Address.objects.filter(user=user, is_default=True).exists():
                _make_default(user, address)
        address.refresh_from_db()
        return success(data=AddressSerializer(address).data, message="Address added.", status_code=201)


class AddressDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def _get(self, request, address_id):
        return Address.objects.filter(user=request.user, pk=address_id).first()

    def get(self, request, address_id):
        address = self._get(request, address_id)
        if not address:
            return error(message="Address not found.", status_code=404)
        return success(data=AddressSerializer(address).data, message="Address retrieved successfully.")

    def patch(self, request, address_id):
        address = self._get(request, address_id)
        if not address:
            return error(message="Address not found.", status_code=404)
        serializer = AddressSerializer(address, data=request.data, partial=True)
        if not serializer.is_valid():
            return error(message="Please check the address.", errors=serializer.errors)

        # Unsetting the default directly isn't allowed: another address must be made default.
        wants_default = serializer.validated_data.pop("is_default", None)
        with transaction.atomic():
            address = serializer.save()
            if wants_default:
                _make_default(request.user, address)
        address.refresh_from_db()
        return success(data=AddressSerializer(address).data, message="Address updated.")

    put = patch

    def delete(self, request, address_id):
        address = self._get(request, address_id)
        if not address:
            return error(message="Address not found.", status_code=404)
        with transaction.atomic():
            was_default = address.is_default
            address.delete()
            if was_default:
                newest = Address.objects.filter(user=request.user).order_by("-updated_at").first()
                if newest:
                    _make_default(request.user, newest)
        return success(data=_list(request.user), message="Address removed.")


class AddressDefaultView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, address_id):
        address = Address.objects.filter(user=request.user, pk=address_id).first()
        if not address:
            return error(message="Address not found.", status_code=404)
        _make_default(request.user, address)
        return success(data=_list(request.user), message="Default address updated.")


class DeliveryAreasView(APIView):
    """The regions we deliver to and their areas, grouped, in English and Arabic."""
    permission_classes = [AllowAny]
    authentication_classes = []

    def get(self, request):
        return success(data=delivery_areas_payload(), message="Delivery areas retrieved successfully.")
