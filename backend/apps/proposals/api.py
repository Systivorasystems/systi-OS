from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.crm.selectors import visible_deals

from . import pdf, serializers, services
from .models import Proposal, ProposalTemplate, ProposalVersion


def visible_proposals(user):
    proposals = Proposal.objects.all()
    if user.has_code("proposals.view_all"):
        return proposals
    return proposals.filter(deal__owner=user)


def _split(data):
    data = dict(data)
    return data, data.pop("lines", None)


class ProposalPermission:
    permission_classes = [HasCode]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @property
    def required_codes(self):
        write = "proposals.approve" if self.action == "approve" else "proposals.manage"
        return {"GET": "proposals.view", "POST": write, "PATCH": write}


class TemplateViewSet(
    ProposalPermission,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = ProposalTemplate.objects.all()
    serializer_class = serializers.ProposalTemplateSerializer

    def perform_create(self, serializer):
        record("proposal.template_created", request=self.request, obj=serializer.save())

    def perform_update(self, serializer):
        record("proposal.template_updated", request=self.request, obj=serializer.save())


class ProposalViewSet(
    ProposalPermission,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.ProposalSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Proposal.objects.none()
        return visible_proposals(self.request.user).prefetch_related("versions__lines")

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        deal = values["deal"]
        if not visible_deals(request.user).filter(pk=deal.pk).exists():
            raise ValidationError({"deal": ["Not found."]})
        data, lines = _split(values["version"])
        proposal = services.create_proposal(
            deal=deal,
            title=values["title"],
            template=values.get("template"),
            data=data,
            lines=lines or [],
            request=request,
        )
        return Response(self.get_serializer(proposal).data, status=201)

    @extend_schema(methods=["get"], responses=serializers.VersionSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.VersionSerializer,
        responses=serializers.VersionSerializer,
    )
    @action(detail=True, methods=["get", "post"])
    def versions(self, request, pk=None):
        proposal = self.get_object()
        if request.method == "GET":
            versions = proposal.versions.prefetch_related("lines")
            return Response(serializers.VersionSerializer(versions, many=True).data)
        serializer = serializers.VersionSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data, lines = _split(serializer.validated_data)
        version = services.new_version(proposal=proposal, data=data, lines=lines, request=request)
        return Response(serializers.VersionSerializer(version).data, status=201)


class VersionViewSet(ProposalPermission, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = serializers.VersionSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return ProposalVersion.objects.none()
        return ProposalVersion.objects.filter(proposal__in=visible_proposals(self.request.user))

    def _respond(self, version):
        return Response(self.get_serializer(self.get_queryset().get(pk=version.pk)).data)

    def partial_update(self, request, pk=None):
        version = self.get_object()
        serializer = self.get_serializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data, lines = _split(serializer.validated_data)
        services.edit_version(version=version, data=data, lines=lines, request=request)
        return self._respond(version)

    @extend_schema(request=None, responses=serializers.VersionSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        version = self.get_object()
        services.approve(version=version, request=request)
        return self._respond(version)

    @extend_schema(
        request=serializers.ProposalOutcomeSerializer, responses=serializers.VersionSerializer
    )
    @action(detail=True, methods=["post"])
    def outcome(self, request, pk=None):
        version = self.get_object()
        serializer = serializers.ProposalOutcomeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.set_outcome(version=version, request=request, **serializer.validated_data)
        return self._respond(version)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY})
    @action(detail=True)
    def pdf(self, request, pk=None):
        version = self.get_object()
        response = HttpResponse(pdf.build(version), content_type="application/pdf")
        name = f"{version.proposal.number}-v{version.number}.pdf"
        response["Content-Disposition"] = f'attachment; filename="{name}"'
        record("proposal.exported", request=request, obj=version)
        return response
