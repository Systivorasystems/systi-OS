from django.db import transaction
from rest_framework import filters, mixins, serializers, viewsets
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.common.permissions import HasCode

from .models import Client, ClientDocument, OnboardingItem


def visible_clients(user):
    clients = Client.objects.all()
    if user.has_code("clients.view_all"):
        return clients
    return clients.filter(account_owner=user)


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = "__all__"
        read_only_fields = ("account_owner",)

    def validate_business(self, value):
        if self.instance and value != self.instance.business:
            raise serializers.ValidationError("A client's business cannot be changed.")
        return value


class OnboardingSerializer(serializers.ModelSerializer):
    class Meta:
        model = OnboardingItem
        fields = "__all__"


class ClientDocumentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ClientDocument
        fields = "__all__"


class ClientPermission:
    permission_classes = [HasCode]
    required_codes = {"GET": "clients.view", "POST": "clients.manage", "PATCH": "clients.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]


Editable = (
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
)


class ClientViewSet(ClientPermission, *Editable):
    serializer_class = ClientSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Client.objects.none()
        return visible_clients(self.request.user)

    @transaction.atomic
    def perform_create(self, serializer):
        business = serializer.validated_data["business"]
        user = self.request.user
        if not (user.has_code("clients.view_all") or business.leads.filter(owner=user).exists()):
            raise ValidationError({"business": ["Not found."]})
        client = serializer.save(account_owner=user)
        record("client.created", request=self.request, obj=client)

    @transaction.atomic
    def perform_update(self, serializer):
        record("client.updated", request=self.request, obj=serializer.save())


class ClientChild(ClientPermission, *Editable):
    """Records that belong to a client and follow the client's visibility."""

    model = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.model.objects.none()
        items = self.model.objects.filter(client__in=visible_clients(self.request.user))
        if value := self.request.query_params.get("client"):
            if not value.replace("-", "").isalnum() or len(value) not in (32, 36):
                raise ValidationError({"client": ["Invalid value."]})
            items = items.filter(client=value)
        return items

    def _check(self, serializer):
        client = serializer.validated_data.get("client")
        if serializer.instance:
            if client and client != serializer.instance.client:
                raise ValidationError({"client": ["This cannot be changed."]})
        elif not visible_clients(self.request.user).filter(pk=client.pk).exists():
            raise ValidationError({"client": ["Not found."]})

    @transaction.atomic
    def perform_create(self, serializer):
        self._check(serializer)
        item = serializer.save()
        record("client.item_created", request=self.request, obj=item)

    @transaction.atomic
    def perform_update(self, serializer):
        self._check(serializer)
        record("client.item_updated", request=self.request, obj=serializer.save())


class OnboardingViewSet(ClientChild):
    model = OnboardingItem
    serializer_class = OnboardingSerializer


class ClientDocumentViewSet(ClientChild):
    model = ClientDocument
    serializer_class = ClientDocumentSerializer
