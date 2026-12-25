from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.common.permissions import HasCode

from . import services
from .models import Article


class ArticleSerializer(serializers.ModelSerializer):
    body = serializers.CharField(max_length=20000)

    class Meta:
        model = Article
        fields = "__all__"
        read_only_fields = ("status", "version", "created_by", "approved_by", "approved_at")


class ArticleApproveSerializer(serializers.Serializer):
    version = serializers.IntegerField(min_value=1)


class ArticleViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = ArticleSerializer
    permission_classes = [HasCode]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @property
    def required_codes(self):
        write = "knowledge.approve" if self.action in ("approve", "archive") else "knowledge.manage"
        return {"GET": "knowledge.view", "POST": write, "PATCH": write}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Article.objects.none()
        user = self.request.user
        articles = Article.objects.all()
        if not (user.has_code("knowledge.manage") or user.has_code("knowledge.approve")):
            articles = articles.filter(status=Article.Status.APPROVED)
        if category := self.request.query_params.get("category"):
            articles = articles.filter(category=category)
        if text := self.request.query_params.get("search"):
            articles = services.search(articles, text[:200])
        return articles

    def _locked(self):
        return Article.objects.select_for_update().get(pk=self.get_object().pk)

    @transaction.atomic
    def create(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        article = serializer.save(created_by=request.user)
        record("article.created", request=request, obj=article)
        return Response(serializer.data, status=201)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        article = self._locked()
        serializer = self.get_serializer(article, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        # Any edit needs a fresh approval before the AI can use the text again.
        serializer.save(
            status=Article.Status.DRAFT,
            version=article.version + 1,
            approved_by=None,
            approved_at=None,
        )
        record("article.updated", request=request, obj=article)
        return Response(serializer.data)

    @extend_schema(request=ArticleApproveSerializer, responses=ArticleSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        data = ArticleApproveSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with transaction.atomic():
            article = self._locked()
            if data.validated_data["version"] != article.version:
                raise ValidationError({"version": ["The article changed. Read it again."]})
            article.status = Article.Status.APPROVED
            article.approved_by = request.user
            article.approved_at = timezone.now()
            article.save()
            record("article.approved", request=request, obj=article)
        return Response(self.get_serializer(article).data)

    @extend_schema(request=None, responses=ArticleSerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request, pk=None):
        with transaction.atomic():
            article = self._locked()
            article.status = Article.Status.ARCHIVED
            article.save()
            record("article.archived", request=request, obj=article)
        return Response(self.get_serializer(article).data)
