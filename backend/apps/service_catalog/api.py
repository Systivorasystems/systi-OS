from django.db import transaction
from rest_framework import filters, mixins, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.utils.encoders import JSONEncoder

from apps.audit.services import record
from apps.common.permissions import HasCode

from . import models, serializers


def snapshot(serializer_class, obj):
    import json

    return json.loads(json.dumps(serializer_class(obj).data, cls=JSONEncoder))


class CatalogViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """No delete: records are deactivated or edited so history stays intact."""

    permission_classes = [HasCode]
    write_code = "catalog.manage"
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @property
    def required_codes(self):
        return {"GET": "catalog.view", "POST": self.write_code, "PATCH": self.write_code}

    def _save(self, serializer, action):
        serializer_class = self.get_serializer_class()
        before = serializer.instance and snapshot(serializer_class, serializer.instance)
        with transaction.atomic():
            obj = serializer.save()
            record(
                f"catalog.{action}",
                request=self.request,
                obj=obj,
                before=before,
                after=snapshot(serializer_class, obj),
            )

    def perform_create(self, serializer):
        self.check_pricing(serializer)
        self._save(serializer, "created")

    def perform_update(self, serializer):
        self.check_pricing(serializer)
        self._save(serializer, "updated")

    def check_pricing(self, serializer):
        pass


class CapabilityViewSet(CatalogViewSet):
    queryset = models.Capability.objects.all()
    serializer_class = serializers.CapabilitySerializer
    search_fields = ["name"]


class TechnologyViewSet(CatalogViewSet):
    queryset = models.Technology.objects.all()
    serializer_class = serializers.TechnologySerializer
    search_fields = ["name"]


class DeliveryTemplateViewSet(CatalogViewSet):
    queryset = models.DeliveryTemplate.objects.all()
    serializer_class = serializers.DeliveryTemplateSerializer
    search_fields = ["name"]


class ServiceViewSet(CatalogViewSet):
    serializer_class = serializers.ServiceSerializer
    search_fields = ["name", "short_description", "category"]
    ordering_fields = ["name", "created_at"]

    def get_queryset(self):
        services = models.Service.objects.prefetch_related("capabilities", "technologies")
        active = self.request.query_params.get("active")
        if active in ("true", "false"):
            services = services.filter(active=active == "true")
        return services.order_by("name")

    def check_pricing(self, serializer):
        new = serializer.validated_data.get("pricing_model")
        old = getattr(serializer.instance, "pricing_model", models.PricingModel.DISCOVERY)
        if new and new != old and not self.request.user.has_code("catalog.manage_pricing"):
            raise PermissionDenied("You cannot change pricing.")


class PackageViewSet(CatalogViewSet):
    queryset = models.ServicePackage.objects.all()
    serializer_class = serializers.PackageSerializer
    search_fields = ["name", "service__name"]


class PriceRuleViewSet(CatalogViewSet):
    queryset = models.ServicePriceRule.objects.all()
    serializer_class = serializers.PriceRuleSerializer
    write_code = "catalog.manage_pricing"
    search_fields = ["service__name"]
