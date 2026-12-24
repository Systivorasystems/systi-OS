import zoneinfo

from rest_framework import serializers
from rest_framework.generics import RetrieveUpdateAPIView, get_object_or_404

from apps.audit.services import record
from apps.common.permissions import HasCode

from .models import CompanyProfile


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = CompanyProfile
        fields = ("id", "name", "website", "email", "phone", "address", "timezone", "currency")

    def validate_timezone(self, value):
        if value not in zoneinfo.available_timezones():
            raise serializers.ValidationError("Unknown timezone.")
        return value

    def validate_currency(self, value):
        value = value.upper()
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError("Use a three-letter currency code.")
        return value


class CompanyView(RetrieveUpdateAPIView):
    serializer_class = CompanySerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "catalog.view", "PATCH": "organization.manage"}
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return get_object_or_404(CompanyProfile.objects.order_by("created_at")[:1])

    def perform_update(self, serializer):
        before = CompanySerializer(serializer.instance).data
        company = serializer.save()
        record(
            "company.updated",
            request=self.request,
            obj=company,
            before=dict(before),
            after=dict(serializer.data),
        )
