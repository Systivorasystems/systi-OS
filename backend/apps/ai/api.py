from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.permissions import HasCode
from apps.leads.api import visible_leads

from . import services
from .models import AIRequest


class AIRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIRequest
        fields = "__all__"


class AskSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=1000)


class LeadBriefSerializer(serializers.Serializer):
    lead = serializers.UUIDField()


class AIView(APIView):
    permission_classes = [HasCode]
    required_codes = {"POST": "ai.use"}

    def require(self, code):
        if not self.request.user.has_code(code):
            raise PermissionDenied()

    def data(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


class AskView(AIView):
    @extend_schema(request=AskSerializer, responses=AIRequestSerializer)
    def post(self, request):
        self.require("knowledge.view")
        entry = services.ask(request.user, self.data(AskSerializer)["question"])
        return Response(AIRequestSerializer(entry).data, status=201)


class LeadBriefView(AIView):
    @extend_schema(request=LeadBriefSerializer, responses=AIRequestSerializer)
    def post(self, request):
        self.require("leads.view")
        lead = visible_leads(request.user).filter(pk=self.data(LeadBriefSerializer)["lead"]).first()
        if not lead:
            raise ValidationError({"lead": ["Not found."]})
        entry = services.lead_brief(request.user, lead)
        return Response(AIRequestSerializer(entry).data, status=201)


class AIRequestViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = AIRequestSerializer
    permission_classes = [HasCode]
    required_codes = {"GET": "ai.use"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return AIRequest.objects.none()
        entries = AIRequest.objects.all()
        if self.request.user.has_code("ai.view_all"):
            return entries
        return entries.filter(user=self.request.user)
