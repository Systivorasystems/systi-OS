from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Kind, Notification, NotificationPreference
from .serializers import CountSerializer, NotificationSerializer, PreferenceSerializer
from .services import preference


class NotificationViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    """The signed-in user's own notifications. Add ?unread=true to filter."""

    serializer_class = NotificationSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Notification.objects.none()
        items = Notification.objects.filter(user=self.request.user, in_app=True)
        if self.request.query_params.get("unread") == "true":
            items = items.filter(read_at__isnull=True)
        return items

    @extend_schema(request=None, responses=NotificationSerializer)
    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        item = self.get_object()
        if not item.read_at:
            item.read_at = timezone.now()
            item.save(update_fields=["read_at", "updated_at"])
        return Response(self.get_serializer(item).data)

    @extend_schema(request=None, responses=CountSerializer)
    @action(detail=False, methods=["post"], url_path="read-all")
    def read_all(self, request):
        now = timezone.now()
        unread = self.get_queryset().filter(read_at__isnull=True)
        return Response({"count": unread.update(read_at=now, updated_at=now)})

    @extend_schema(responses=CountSerializer)
    @action(detail=False, url_path="unread-count")
    def unread_count(self, request):
        return Response({"count": self.get_queryset().filter(read_at__isnull=True).count()})


class PreferenceView(APIView):
    """Which notifications the signed-in user gets in the app and by email."""

    permission_classes = [IsAuthenticated]

    def _all(self, user):
        rows = [preference(user, kind) for kind in Kind.values]
        return [{"kind": row.kind, "in_app": row.in_app, "email": row.email} for row in rows]

    @extend_schema(responses=PreferenceSerializer(many=True))
    def get(self, request):
        return Response(self._all(request.user))

    @extend_schema(request=PreferenceSerializer, responses=PreferenceSerializer(many=True))
    def patch(self, request):
        serializer = PreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        NotificationPreference.objects.update_or_create(
            user=request.user, kind=data.pop("kind"), defaults=data
        )
        return Response(self._all(request.user))
