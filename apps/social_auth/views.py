import jwt
from jwt import PyJWKClient

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from google.oauth2 import id_token as google_id_token
from google.auth.transport import requests as google_requests

from apps.user.models import UserProfile

User = get_user_model()

GOOGLE_ISSUERS = {"accounts.google.com", "https://accounts.google.com"}
APPLE_ISSUER = "https://appleid.apple.com"
APPLE_JWKS_URL = "https://appleid.apple.com/auth/keys"

# Cached between requests
_apple_jwk_client = PyJWKClient(APPLE_JWKS_URL, cache_keys=True)


class TokenError(Exception):
    pass


def detect_provider(token: str) -> str:
    """Only used to choose the verifier. NOT trusted for anything else."""
    try:
        unverified = jwt.decode(token, options={"verify_signature": False})
    except Exception:
        raise TokenError("Malformed token")

    iss = unverified.get("iss")
    if iss in GOOGLE_ISSUERS:
        return "google"
    if iss == APPLE_ISSUER:
        return "apple"
    raise TokenError("Unsupported token issuer")


def verify_google(token: str) -> dict:
    decoded = google_id_token.verify_oauth2_token(
        token,
        google_requests.Request(),
        audience=settings.GOOGLE_OAUTH_AUD_ID,
    )
    return {
        "provider": "google",
        "sub": decoded.get("sub"),
        "email": decoded.get("email"),
        "email_verified": bool(decoded.get("email_verified")),
        "name": decoded.get("name") or "",
    }


def verify_apple(token: str) -> dict:
    signing_key = _apple_jwk_client.get_signing_key_from_jwt(token)
    decoded = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=settings.APPLE_CLIENT_IDS,  # list allowed
        issuer=APPLE_ISSUER,
    )
    return {
        "provider": "apple",
        "sub": decoded.get("sub"),
        "email": decoded.get("email"),  # may be missing after first login
        "email_verified": decoded.get("email_verified") in (True, "true"),
        "name": "",  # Apple never puts name in the token
    }


VERIFIERS = {"google": verify_google, "apple": verify_apple}


class SocialLoginView(APIView):
    authentication_classes = []
    permission_classes = []

    def post(self, request):
        token = request.data.get("id_token")

        if not token:
            return Response(
                {"message": "id_token is required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if token.count(".") != 2:
            return Response(
                {"message": "Invalid token format. Send an ID token (JWT)."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # 1) Detect provider, 2) fully verify with that provider
        try:
            provider = detect_provider(token)
            info = VERIFIERS[provider](token)
        except TokenError as e:
            return Response({"message": str(e)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response(
                {"message": "Invalid ID token", "error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )

        sub = info["sub"]
        email = info["email"]
        email_verified = info["email_verified"]

        if not sub:
            return Response(
                {"message": "Invalid token: no subject"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Name: Google -> token, Apple -> request body (first login only)
        if provider == "google":
            name_parts = info["name"].strip().split()
            first_name = name_parts[0] if name_parts else ""
            last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else ""
        else:
            first_name = (request.data.get("first_name") or "").strip()
            last_name = (request.data.get("last_name") or "").strip()

        with transaction.atomic():
            user = None

            # Apple: stable lookup by sub
            if provider == "apple":
                user = User.objects.filter(apple_id=sub).first()

            # Link / find by verified email
            if not user and email and email_verified:
                user = User.objects.filter(email=email).first()
                if user and provider == "apple" and not user.apple_id:
                    user.apple_id = sub
                    user.save(update_fields=["apple_id"])

            # Create new user
            if not user:
                if not email:
                    return Response(
                        {
                            "message": (
                                "No email received. For Apple: remove the app from "
                                "Settings > Apple ID > Sign in with Apple and try again."
                            )
                        },
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                extra = {"apple_id": sub} if provider == "apple" else {}
                user = User.objects.create(
                    email=email,
                    is_verified=True,
                    term_and_condition_accepted=True,
                    privacy_policy_accepted=True,
                    **extra,
                )

            # Profile: only touch it if we have a name
            profile, created = UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "accepted_terms": True,
                },
            )
            if not created and (first_name or last_name):
                profile.first_name = first_name or profile.first_name
                profile.last_name = last_name or profile.last_name
                profile.save(update_fields=["first_name", "last_name"])

        refresh_token = RefreshToken.for_user(user)

        return Response(
            {
                "status": "success",
                "message": "Signin successful.",
                "provider": provider,
                "data": {
                    "id": user.id,
                    "email": user.email,
                    "avatar": user.avatar.url if user.avatar else None,
                    "role": user.role,
                },
                "access_token": str(refresh_token.access_token),
                "refresh_token": str(refresh_token),
            },
            status=status.HTTP_200_OK,
        )