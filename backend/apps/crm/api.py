from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import filters, mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.services import record
from apps.common.permissions import HasCode

from . import selectors, serializers, services
from .models import Activity, Contact, Deal, PipelineStage

ListCreate = (mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet)


def _require(queryset, obj, field):
    """Reject a related record the user cannot see, without confirming that it exists."""
    if obj and not queryset.filter(pk=obj.pk).exists():
        raise ValidationError({field: ["Not found."]})


class CrmView:
    permission_classes = [HasCode]
    required_codes = {"GET": "crm.view", "POST": "crm.manage", "PATCH": "crm.manage"}
    http_method_names = ["get", "post", "patch", "head", "options"]

    def filtered(self, queryset, *fields):
        for field in fields:
            if value := self.request.query_params.get(field):
                try:
                    queryset = queryset.filter(**{field: value})
                except (ValueError, DjangoValidationError) as error:
                    raise ValidationError({field: ["Invalid value."]}) from error
        return queryset


class StageViewSet(CrmView, mixins.UpdateModelMixin, *ListCreate):
    queryset = PipelineStage.objects.all()
    serializer_class = serializers.StageSerializer
    required_codes = {"GET": "crm.view", "POST": "crm.stages", "PATCH": "crm.stages"}

    def perform_create(self, serializer):
        record("stage.created", request=self.request, obj=serializer.save())

    def perform_update(self, serializer):
        record("stage.updated", request=self.request, obj=serializer.save())


class ContactViewSet(CrmView, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, *ListCreate):
    serializer_class = serializers.ContactSerializer
    filter_backends = [filters.SearchFilter]
    search_fields = ["name", "email", "business__name"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Contact.objects.none()
        return self.filtered(selectors.visible_contacts(self.request.user), "business")

    def _check_business(self, serializer):
        if business := serializer.validated_data.get("business"):
            leads = selectors.crm_leads(self.request.user).filter(business=business)
            deals = selectors.visible_deals(self.request.user).filter(lead__business=business)
            if not (leads.exists() or deals.exists()):
                raise ValidationError({"business": ["Not found."]})

    @transaction.atomic
    def perform_create(self, serializer):
        self._check_business(serializer)
        record("contact.created", request=self.request, obj=serializer.save())

    @transaction.atomic
    def perform_update(self, serializer):
        record("contact.updated", request=self.request, obj=serializer.save())


class DealViewSet(CrmView, mixins.RetrieveModelMixin, mixins.UpdateModelMixin, *ListCreate):
    serializer_class = serializers.DealSerializer
    filter_backends = [filters.SearchFilter, filters.OrderingFilter]
    search_fields = ["title", "lead__business__name"]
    ordering_fields = ["created_at", "expected_value", "expected_close_date"]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Deal.objects.none()
        deals = selectors.visible_deals(self.request.user)
        deals = deals.prefetch_related("services", "contacts").order_by("-created_at")
        return self.filtered(deals, "stage", "lead", "owner")

    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        lead = data.pop("lead")
        _require(selectors.crm_leads(request.user), lead, "lead")
        deal = services.create_deal(lead=lead, data=data, request=request)
        return Response(self.get_serializer(deal).data, status=201)

    @transaction.atomic
    def perform_update(self, serializer):
        deal = Deal.objects.select_for_update().get(pk=serializer.instance.pk)
        if deal.stage.kind != "open":
            raise ValidationError({"stage": ["A closed deal cannot be edited."]})
        fields = ("title", "expected_value", "currency", "confidence", "expected_close_date")
        before = {f: str(getattr(deal, f)) for f in fields}
        serializer.instance = deal
        deal = serializer.save()
        after = {f: str(getattr(deal, f)) for f in fields}
        record("deal.updated", request=self.request, obj=deal, before=before, after=after)

    @extend_schema(request=serializers.StageChangeSerializer, responses=serializers.DealSerializer)
    @action(detail=True, methods=["post"])
    def stage(self, request, pk=None):
        serializer = serializers.StageChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        deal = services.change_stage(
            deal=self.get_object(), request=request, **serializer.validated_data
        )
        return Response(serializers.DealSerializer(deal).data)


class ActivityViewSet(CrmView, *ListCreate):
    """The timeline is append-only."""

    serializer_class = serializers.ActivitySerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Activity.objects.none()
        activities = selectors.visible_activities(self.request.user)
        return self.filtered(activities, "lead", "deal", "contact", "kind")

    @transaction.atomic
    def perform_create(self, serializer):
        user, data = self.request.user, serializer.validated_data
        if data.get("deal"):
            _require(selectors.visible_deals(user), data["deal"], "deal")
        else:
            _require(selectors.crm_leads(user), data["lead"], "lead")
        activity = serializer.save(created_by=user)
        record("activity.created", request=self.request, obj=activity)


class SummaryView(APIView):
    permission_classes = [HasCode]
    required_codes = {"GET": "crm.view"}

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        return Response(services.summary(selectors.visible_deals(request.user)))
