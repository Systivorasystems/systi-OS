from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.common.permissions import HasCode

from . import serializers, services
from .models import Lead, LeadSource


def visible_leads(user):
    leads = Lead.objects.select_related("business")
    return leads if user.has_code("leads.view_all") else leads.filter(owner=user)


class LeadViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [HasCode]
    serializer_class = serializers.LeadSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["business__name", "business__city", "business__industry"]
    ordering_fields = ["created_at", "next_action_at"]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @property
    def required_codes(self):
        write = "leads.assign" if self.action == "assign" else "leads.manage"
        return {"GET": "leads.view", "POST": write, "PATCH": write}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Lead.objects.none()
        leads = visible_leads(self.request.user).order_by("-created_at")
        for field in ("status", "priority"):
            if value := self.request.query_params.get(field):
                leads = leads.filter(**{field: value})
        return leads

    def _input(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data

    @extend_schema(request=serializers.LeadCreateSerializer)
    def create(self, request):
        data = dict(self._input(serializers.LeadCreateSerializer))
        lead, duplicate, _ = services.create_lead(
            data=data, source=data.pop("source"), request=request, owner=request.user
        )
        if duplicate:
            raise ValidationError({"duplicate_business": [str(duplicate.pk)]})
        return Response(serializers.LeadSerializer(lead).data, status=201)

    @transaction.atomic
    def perform_update(self, serializer):
        lead = serializer.instance
        lifting = lead.do_not_contact and serializer.validated_data.get("do_not_contact") is False
        if lifting and not self.request.user.has_code("leads.assign"):
            raise PermissionDenied("You cannot remove do-not-contact.")
        fields = ("priority", "do_not_contact", "tags", "next_action_at")
        before = {f: str(getattr(lead, f)) for f in fields}
        lead = serializer.save()
        after = {f: str(getattr(lead, f)) for f in fields}
        record("lead.updated", request=self.request, obj=lead, before=before, after=after)

    @extend_schema(request=serializers.AssignSerializer, responses=serializers.LeadSerializer)
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def assign(self, request, pk=None):
        lead = self.get_object()
        owner = self._input(serializers.AssignSerializer)["owner"]
        if not owner.has_code("leads.view"):
            raise ValidationError({"owner": ["This user cannot view leads."]})
        before = {"owner": str(lead.owner_id)}
        lead.owner = owner
        lead.save(update_fields=["owner", "updated_at"])
        after = {"owner": str(owner.pk)}
        record("lead.assigned", request=request, obj=lead, before=before, after=after)
        return Response(serializers.LeadSerializer(lead).data)

    @extend_schema(request=serializers.StatusSerializer, responses=serializers.LeadSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, pk=None):
        data = self._input(serializers.StatusSerializer)
        lead = services.change_status(self.get_object(), data["status"], data["reason"], request)
        return Response(serializers.LeadSerializer(lead).data)

    @extend_schema(
        request=serializers.EvidenceSerializer,
        responses=serializers.EvidenceSerializer(many=True),
    )
    @action(detail=True, methods=["get", "post"])
    def evidence(self, request, pk=None):
        lead = self.get_object()
        if request.method == "POST":
            serializer = serializers.EvidenceSerializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            with transaction.atomic():
                item = serializer.save(lead=lead)
                record("lead.evidence_added", request=request, obj=item)
            return Response(serializer.data, status=201)
        page = self.paginate_queryset(lead.evidence.all())
        return self.get_paginated_response(serializers.EvidenceSerializer(page, many=True).data)


class SourceViewSet(mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet):
    queryset = LeadSource.objects.order_by("name")
    serializer_class = serializers.SourceSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "leads.view", "POST": "leads.import"}

    def perform_create(self, serializer):
        record("lead_source.created", request=self.request, obj=serializer.save())
