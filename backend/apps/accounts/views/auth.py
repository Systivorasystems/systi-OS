from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle

from apps.accounts.models import User
from apps.accounts.serializers.auth import (
    LoginSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetSerializer,
)
from apps.accounts.serializers.users import MeSerializer
from apps.audit.services import record


class PublicView(GenericAPIView):
    permission_classes = [AllowAny]

    def valid_data(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CsrfView(PublicView):
    @extend_schema(request=None, responses={204: None})
    def get(self, request):
        return Response(status=204)


@method_decorator(csrf_protect, name="dispatch")
class LoginView(PublicView):
    serializer_class = LoginSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(responses=MeSerializer)
    def post(self, request):
        user = authenticate(request, **self.valid_data(request))
        if user is None:
            raise AuthenticationFailed("Invalid email or password.")
        login(request, user)
        return Response(MeSerializer(user).data)


class LogoutView(GenericAPIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        logout(request)
        return Response(status=204)


class MeView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MeSerializer

    def get(self, request):
        return Response(self.get_serializer(request.user).data)


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetView(PublicView):
    serializer_class = PasswordResetSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password_reset"

    @extend_schema(responses={204: None})
    def post(self, request):
        email = self.valid_data(request)["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user and user.has_usable_password():
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = f"{settings.FRONTEND_URL}/reset-password#uid={uid}&token={token}"
            send_mail("Reset your Systivora OS password", link, None, [user.email])
            record("auth.password_reset_requested", request=request, obj=user)
        # Same answer either way, so accounts cannot be discovered.
        return Response(status=204)


@method_decorator(csrf_protect, name="dispatch")
class PasswordResetConfirmView(PublicView):
    serializer_class = PasswordResetConfirmSerializer
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(responses={204: None})
    def post(self, request):
        data = self.valid_data(request)
        try:
            pk = urlsafe_base64_decode(data["uid"]).decode()
            user = User.objects.filter(pk=pk, is_active=True).first()
        except (ValueError, TypeError, DjangoValidationError):
            user = None
        if not user or not default_token_generator.check_token(user, data["token"]):
            raise ValidationError({"token": ["This reset link is invalid or has expired."]})
        user.set_password(data["password"])
        user.save(update_fields=["password", "updated_at"])
        record("auth.password_reset", request=request, actor=user, obj=user)
        return Response(status=204)
