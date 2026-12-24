from rest_framework import filters, serializers, viewsets

from apps.common.permissions import HasCode

from .models import Client


class ClientSerializer(serializers.ModelSerializer):
    class Meta:
        model = Client
        fields = "__all__"


class ClientViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ClientSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "clients.view"}
    filter_backends = [filters.SearchFilter]
    search_fields = ["name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Client.objects.none()
        clients = Client.objects.all()
        if self.request.user.has_code("clients.view_all"):
            return clients
        return clients.filter(account_owner=self.request.user)
