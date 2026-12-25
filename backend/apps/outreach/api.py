from django.db import transaction
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.leads.api import visible_leads

from . import serializers, services, tasks
from .models import Campaign, EmailTemplate, Message, Suppression

ListCreate = (mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet)


def visible_campaigns(user):
    campaigns = Campaign.objects.all()
    return campaigns if user.has_code("outreach.view_all") else campaigns.filter(created_by=user)


def _input(serializer_class, request):
    serializer = serializer_class(data=request.data)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


class OutreachView:
    permission_classes = [HasCode]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @property
    def required_codes(self):
        write = {"approve": "outreach.approve", "send": "outreach.send"}.get(
            self.action, "outreach.manage"
        )
        return {"GET": "outreach.view", "POST": write, "PATCH": write}


class TemplateViewSet(
    OutreachView, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, *ListCreate
):
    queryset = EmailTemplate.objects.all()
    serializer_class = serializers.TemplateSerializer

    def perform_create(self, serializer):
        record("outreach.template_created", request=self.request, obj=serializer.save())

    def perform_update(self, serializer):
        record("outreach.template_updated", request=self.request, obj=serializer.save())


class CampaignViewSet(
    OutreachView, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, *ListCreate
):
    serializer_class = serializers.CampaignSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Campaign.objects.none()
        return visible_campaigns(self.request.user)

    def perform_create(self, serializer):
        campaign = serializer.save(created_by=self.request.user)
        record("outreach.campaign_created", request=self.request, obj=campaign)

    def perform_update(self, serializer):
        record("outreach.campaign_updated", request=self.request, obj=serializer.save())

    @extend_schema(request=serializers.DraftsSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def drafts(self, request, pk=None):
        campaign = self.get_object()
        allowed = visible_leads(request.user)
        created, skipped = [], []
        for item in _input(serializers.DraftsSerializer, request)["recipients"]:
            lead, contact = item["lead"], item.get("contact")
            try:
                if not allowed.filter(pk=lead.pk).exists():
                    raise ValidationError("Lead not found.")
                if contact and contact.business_id != lead.business_id:
                    raise ValidationError("Contact not found.")
                with transaction.atomic():
                    message = services.make_draft(campaign, lead, contact, request.user)
                created.append(str(message.pk))
            except ValidationError as error:
                skipped.append({"lead": str(lead.pk), "reason": str(error.detail[0])})
        return Response({"created": created, "skipped": skipped}, status=201 if created else 200)

    @extend_schema(request=serializers.ApproveSerializer, responses=OpenApiTypes.OBJECT)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        ids = _input(serializers.ApproveSerializer, request)["messages"]
        count = services.approve(self.get_object(), ids, request.user, request)
        return Response({"approved": count})


class MessageViewSet(
    OutreachView,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.MessageSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Message.objects.none()
        user = self.request.user
        messages = Message.objects.filter(campaign__in=visible_campaigns(user))
        for field in ("status", "campaign"):
            if value := self.request.query_params.get(field):
                if field == "status" and value not in Message.Status.values:
                    raise ValidationError({field: ["Invalid value."]})
                if field == "campaign" and not value.replace("-", "").isalnum():
                    raise ValidationError({field: ["Invalid value."]})
                messages = messages.filter(**{field: value})
        return messages.prefetch_related("evidence").order_by("-created_at")

    @transaction.atomic
    def perform_update(self, serializer):
        message = Message.objects.select_for_update().get(pk=serializer.instance.pk)
        if message.status not in services.PENDING:
            raise ValidationError({"status": ["This message can no longer be edited."]})
        serializer.instance = message
        # Any edit removes the approval.
        serializer.save(status="draft", approved_by=None, approved_at=None, scheduled_for=None)
        record("outreach.edited", request=self.request, obj=message)

    @extend_schema(request=None, responses=serializers.MessageSerializer)
    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        message = self.get_object()
        with transaction.atomic():
            message = Message.objects.select_for_update().get(pk=message.pk)
            if message.status in ("sending", "sent"):
                return Response(self.get_serializer(message).data)  # safe to repeat
            if message.status != "approved":
                raise ValidationError({"status": ["Only an approved message can be sent."]})
            if reason := services.blocked_reason(message.lead, message.recipient):
                raise ValidationError({"recipient": [reason]})
            if not message.scheduled_for:
                message.scheduled_for = timezone.now()
                message.save(update_fields=["scheduled_for", "updated_at"])
                record("outreach.send_requested", request=request, obj=message)
                transaction.on_commit(lambda: tasks.send_message.delay(str(message.pk)))
        return Response(self.get_serializer(message).data, status=202)

    @extend_schema(request=serializers.OutcomeSerializer, responses=serializers.MessageSerializer)
    @action(detail=True, methods=["post"])
    def outcome(self, request, pk=None):
        kind = _input(serializers.OutcomeSerializer, request)["outcome"]
        message = services.apply_outcome(self.get_object(), kind, request)
        return Response(self.get_serializer(message).data)


class SuppressionViewSet(OutreachView, mixins.DestroyModelMixin, *ListCreate):
    queryset = Suppression.objects.all()
    serializer_class = serializers.SuppressionSerializer

    @property
    def required_codes(self):
        return {
            "GET": "outreach.view",
            "POST": "outreach.manage",
            "DELETE": "outreach.suppressions",
        }

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        # An address that is already suppressed is a success, not an error.
        serializer.fields["email"].validators = [
            v for v in serializer.fields["email"].validators if not hasattr(v, "queryset")
        ]
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        item = services.suppress(
            data["email"], data.get("reason", "manual"), data.get("note", ""), request
        )
        return Response(self.get_serializer(item).data, status=201)

    @transaction.atomic
    def perform_destroy(self, instance):
        record(
            "outreach.unsuppressed",
            request=self.request,
            obj=instance,
            before={"email": instance.email, "reason": instance.reason},
        )
        instance.delete()
