from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.throttling import ScopedRateThrottle

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.leads.api import visible_leads
from apps.leads.models import Lead

from .models import AuditFinding, ServiceMatch, WebsiteAudit
from .tasks import NOTE, run_audit

COOLDOWN = timedelta(minutes=10)


class FindingSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditFinding
        fields = ("check_code", "outcome", "detail", "page_url", "observed_at")


class MatchSerializer(serializers.ModelSerializer):
    service_name = serializers.CharField(source="service.name", read_only=True)

    class Meta:
        model = ServiceMatch
        fields = ("service", "service_name", "score", "reasons")


class WebsiteAuditSerializer(serializers.ModelSerializer):
    lead = serializers.PrimaryKeyRelatedField(queryset=Lead.objects.all())
    findings = FindingSerializer(many=True, read_only=True)
    matches = MatchSerializer(many=True, read_only=True)
    limitations = serializers.SerializerMethodField()

    class Meta:
        model = WebsiteAudit
        fields = "__all__"
        read_only_fields = (
            "requested_by",
            "status",
            "url",
            "final_url",
            "pages_checked",
            "finished_at",
        )

    def get_limitations(self, obj) -> str:
        return NOTE


@extend_schema_view(list=extend_schema(parameters=[OpenApiParameter("lead", str)]))
class WebsiteAuditViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = WebsiteAuditSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "leads.view", "POST": "website_audit.run"}
    throttle_scope = "website_audit"

    def get_throttles(self):
        return [ScopedRateThrottle()] if self.action == "create" else []

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return WebsiteAudit.objects.none()
        audits = WebsiteAudit.objects.filter(lead__in=visible_leads(self.request.user))
        if lead := self.request.query_params.get("lead"):
            try:
                audits = audits.filter(lead_id=serializers.UUIDField().to_internal_value(lead))
            except serializers.ValidationError as error:
                raise ValidationError({"lead": error.detail}) from error
        return audits.prefetch_related("findings", "matches__service")

    @transaction.atomic
    def perform_create(self, serializer):
        wanted = serializer.validated_data["lead"]
        # The row lock stops two requests from starting the same audit.
        lead = (
            visible_leads(self.request.user)
            .select_for_update(of=("self",))
            .filter(pk=wanted.pk)
            .first()
        )
        if not lead:
            raise ValidationError({"lead": ["Lead not found."]})
        recent = lead.audits.exclude(status="failed").filter(
            created_at__gte=timezone.now() - COOLDOWN
        )
        if recent.exists():
            raise ValidationError({"lead": ["This lead was audited in the last 10 minutes."]})
        item = serializer.save(
            lead=lead, requested_by=self.request.user, url=lead.business.website_url
        )
        record("website_audit.requested", request=self.request, obj=item)
        transaction.on_commit(lambda: run_audit.delay(str(item.pk)))
