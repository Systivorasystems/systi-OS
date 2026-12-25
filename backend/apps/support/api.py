from datetime import timedelta

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.clients.api import visible_clients
from apps.common.permissions import HasCode
from apps.projects.api import _filtered
from apps.proposals.services import today

from . import serializers, services
from .models import MaintenancePlan, Ticket


class SupportPermission:
    permission_classes = [HasCode]
    required_codes = {"GET": "support.view", "POST": "support.manage", "PATCH": "support.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]


Records = (mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet)


def _check_client(user, client):
    if not (user.has_code("support.view_all") or visible_clients(user).filter(pk=client.pk)):
        raise ValidationError({"client": ["Not found."]})


class TicketViewSet(SupportPermission, *Records):
    serializer_class = serializers.TicketSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Ticket.objects.none()
        tickets = services.visible_tickets(self.request.user)
        if status := self.request.query_params.get("status"):
            tickets = tickets.filter(status=status)
        return _filtered(self.request, tickets, "client", "project", "owner")

    @transaction.atomic
    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        project = data.get("project")
        if not (project and services.visible_projects(request.user).filter(pk=project.pk)):
            _check_client(request.user, data["client"])
        reported_on = data.get("reported_on") or today()
        coverage = data.get("coverage") or services.coverage_for(
            client=data["client"],
            project=project,
            kind=data["kind"],
            reported_on=reported_on,
        )
        ticket = serializer.save(reported_on=reported_on, coverage=coverage)
        services.stamp_status(ticket)
        ticket.save()
        record("ticket.created", request=request, obj=ticket, after={"coverage": coverage})
        return Response(self.get_serializer(ticket).data, status=201)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        ticket = Ticket.objects.select_for_update().get(pk=self.get_object().pk)
        before = {"status": ticket.status, "coverage": ticket.coverage, "kind": ticket.kind}
        serializer = self.get_serializer(ticket, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        ticket = serializer.save()
        # A new kind changes the suggestion, unless a person has already decided.
        if "kind" in data and "coverage" not in data and not ticket.coverage_reason:
            ticket.coverage = services.coverage_for(
                client=ticket.client,
                project=ticket.project,
                kind=ticket.kind,
                reported_on=ticket.reported_on,
            )
        services.stamp_status(ticket)
        ticket.save()
        after = {"status": ticket.status, "coverage": ticket.coverage, "kind": ticket.kind}
        record("ticket.updated", request=request, obj=ticket, before=before, after=after)
        return Response(self.get_serializer(ticket).data)

    @extend_schema(methods=["get"], responses=serializers.CommentSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.CommentSerializer,
        responses=serializers.CommentSerializer,
    )
    @action(detail=True, methods=["get", "post"])
    def comments(self, request, pk=None):
        ticket = self.get_object()
        if request.method == "GET":
            return Response(serializers.CommentSerializer(ticket.comments.all(), many=True).data)
        serializer = serializers.CommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            comment = serializer.save(ticket=ticket, author=request.user)
            if not comment.is_internal:
                Ticket.objects.filter(pk=ticket.pk, first_response_at=None).update(
                    first_response_at=timezone.now()
                )
            record("ticket.commented", request=request, obj=comment)
        return Response(serializer.data, status=201)


class PlanViewSet(SupportPermission, mixins.CreateModelMixin, *Records):
    serializer_class = serializers.PlanSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return MaintenancePlan.objects.none()
        plans = MaintenancePlan.objects.all()
        user = self.request.user
        if not user.has_code("support.view_all"):
            plans = plans.filter(client__in=visible_clients(user))
        if days := self.request.query_params.get("renewing_within"):
            if not days.isdigit() or int(days) > 365:
                raise ValidationError({"renewing_within": ["Use 0 to 365 days."]})
            limit = today() + timedelta(days=int(days))
            plans = plans.filter(is_active=True, renews_on__lte=limit)
        return _filtered(self.request, plans, "client")

    @transaction.atomic
    def perform_create(self, serializer):
        _check_client(self.request.user, serializer.validated_data["client"])
        record("plan.created", request=self.request, obj=serializer.save())

    @transaction.atomic
    def partial_update(self, request, pk=None):
        plan = self.get_object()
        serializer = self.get_serializer(plan, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("client", plan.client) != plan.client:
            raise ValidationError({"client": ["This cannot be changed."]})
        serializer.save()
        record("plan.updated", request=request, obj=plan)
        return Response(serializer.data)

    @extend_schema(methods=["get"], responses=serializers.MaintenanceLogSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.MaintenanceLogSerializer,
        responses=serializers.MaintenanceLogSerializer,
    )
    @action(detail=True, methods=["get", "post"])
    def logs(self, request, pk=None):
        plan = self.get_object()
        if request.method == "GET":
            logs = serializers.MaintenanceLogSerializer(plan.logs.all(), many=True)
            return Response(logs.data)
        serializer = serializers.MaintenanceLogSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            entry = serializer.save(plan=plan, performed_by=request.user)
            record("maintenance.logged", request=request, obj=entry)
        return Response(serializer.data, status=201)
