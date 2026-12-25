from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.audit.services import record
from apps.common.permissions import HasCode
from apps.crm.selectors import visible_deals

from . import serializers, services
from .models import ChangeRequest, Deliverable, Milestone, Project, Task


def _valid(serializer_class, request, **kwargs):
    serializer = serializer_class(data=request.data, **kwargs)
    serializer.is_valid(raise_exception=True)
    return serializer


def _filtered(request, queryset, *fields):
    for field in fields:
        if value := request.query_params.get(field):
            if len(value) not in (32, 36) or not value.replace("-", "").isalnum():
                raise ValidationError({field: ["Invalid value."]})
            queryset = queryset.filter(**{field: value})
    return queryset


class ProjectPermission:
    """projects.manage runs a project; tasks.work is for doing the work."""

    permission_classes = [HasCode]
    http_method_names = ["get", "post", "patch", "head", "options"]
    work_actions = ()

    @property
    def required_codes(self):
        write = "tasks.work" if self.action in self.work_actions else "projects.manage"
        return {"GET": "projects.view", "POST": write, "PATCH": write}


class ProjectViewSet(
    ProjectPermission,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.ProjectSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Project.objects.none()
        return (
            services.visible_projects(self.request.user)
            .select_related("client", "support_window")
            .prefetch_related("members", "services")
        )

    def create(self, request):
        data = dict(
            _valid(
                serializers.ProjectSerializer, request, context=self.get_serializer_context()
            ).validated_data
        )
        data.pop("status", None)
        deal = data.pop("deal")
        user = request.user
        if not (
            user.has_code("projects.view_all") or visible_deals(user).filter(pk=deal.pk).exists()
        ):
            raise ValidationError({"deal": ["Not found."]})
        project, created = services.create_from_deal(deal=deal, data=data, request=request)
        if not created and not self.get_queryset().filter(pk=project.pk).exists():
            raise PermissionDenied("This deal already has a project.")
        return Response(self.get_serializer(project).data, status=201 if created else 200)

    @transaction.atomic
    def partial_update(self, request, pk=None):
        project = services.lock_open(self.get_object().pk)
        serializer = self.get_serializer(project, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("deal", project.deal) != project.deal:
            raise ValidationError({"deal": ["This cannot be changed."]})
        serializer.save()
        record("project.updated", request=request, obj=project)
        return Response(serializer.data)

    @extend_schema(request=serializers.CompleteSerializer, responses=serializers.ProjectSerializer)
    @action(detail=True, methods=["post"])
    def complete(self, request, pk=None):
        data = _valid(serializers.CompleteSerializer, request).validated_data
        project = services.complete(project=self.get_object(), request=request, **data)
        return Response(self.get_serializer(self.get_queryset().get(pk=project.pk)).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    @action(detail=True)
    def health(self, request, pk=None):
        return Response(services.health(self.get_object()))

    @extend_schema(methods=["get"], responses=serializers.TaskSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.TaskSerializer,
        responses=serializers.TaskSerializer,
    )
    @action(detail=True, methods=["get", "post"])
    def tasks(self, request, pk=None):
        project = self.get_object()
        if request.method == "GET":
            tasks = project.tasks.prefetch_related("depends_on")
            page = self.paginate_queryset(tasks)
            data = serializers.TaskSerializer(page, many=True).data
            return self.get_paginated_response(data)
        with transaction.atomic():
            project = services.lock_open(project.pk)
            serializer = _valid(serializers.TaskSerializer, request)
            services.check_task(project, None, serializer.validated_data)
            task = serializer.save(project=project)
            record("task.created", request=request, obj=task)
        return Response(serializer.data, status=201)


class TaskViewSet(
    ProjectPermission,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    serializer_class = serializers.TaskSerializer
    work_actions = ("partial_update", "work_logs")
    # An assignee may move their task along; everything else needs projects.manage.
    assignee_fields = {"status", "blocked_reason"}

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Task.objects.none()
        tasks = Task.objects.filter(
            project__in=services.visible_projects(self.request.user)
        ).prefetch_related("depends_on")
        if self.request.query_params.get("mine") == "true":
            tasks = tasks.filter(assignee=self.request.user)
        return _filtered(self.request, tasks, "project", "milestone", "assignee")

    def _check_own(self, task):
        user = self.request.user
        if task.assignee_id != user.pk and not user.has_code("projects.manage"):
            raise PermissionDenied("This task is not assigned to you.")

    @transaction.atomic
    def partial_update(self, request, pk=None):
        task = self.get_object()
        project = services.lock_open(task.project_id)
        task = Task.objects.get(pk=task.pk)
        self._check_own(task)
        if not request.user.has_code("projects.manage"):
            if set(request.data) - self.assignee_fields:
                raise PermissionDenied("You can only change the status of your task.")
        serializer = self.get_serializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        services.check_task(project, task, serializer.validated_data)
        before = {"status": task.status}
        task = serializer.save()
        record(
            "task.updated", request=request, obj=task, before=before, after={"status": task.status}
        )
        return Response(serializer.data)

    @extend_schema(methods=["get"], responses=serializers.WorkLogSerializer(many=True))
    @extend_schema(
        methods=["post"],
        request=serializers.WorkLogSerializer,
        responses=serializers.WorkLogSerializer,
    )
    @action(detail=True, methods=["get", "post"], url_path="work-logs")
    def work_logs(self, request, pk=None):
        task = self.get_object()
        if request.method == "GET":
            return Response(serializers.WorkLogSerializer(task.work_logs.all(), many=True).data)
        with transaction.atomic():
            services.lock_open(task.project_id)
            self._check_own(task)
            serializer = _valid(serializers.WorkLogSerializer, request)
            worked_on = serializer.validated_data.get("worked_on") or services.today()
            entry = serializer.save(task=task, user=request.user, worked_on=worked_on)
            record("worklog.created", request=request, obj=entry)
        return Response(serializer.data, status=201)


class ProjectChild(
    ProjectPermission,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    model = None

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return self.model.objects.none()
        items = self.model.objects.filter(project__in=services.visible_projects(self.request.user))
        return _filtered(self.request, items, "project")

    def extra(self):
        return {}

    @transaction.atomic
    def perform_create(self, serializer):
        project = serializer.validated_data["project"]
        if not services.visible_projects(self.request.user).filter(pk=project.pk).exists():
            raise ValidationError({"project": ["Not found."]})
        services.lock_open(project.pk)
        item = serializer.save(**self.extra())
        record(f"{item._meta.model_name}.created", request=self.request, obj=item)


class MilestoneViewSet(ProjectChild):
    model = Milestone
    serializer_class = serializers.ProjectMilestoneSerializer

    @transaction.atomic
    def partial_update(self, request, pk=None):
        milestone = self.get_object()
        services.lock_open(milestone.project_id)
        milestone = Milestone.objects.get(pk=milestone.pk)
        serializer = self.get_serializer(milestone, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("project", milestone.project) != milestone.project:
            raise ValidationError({"project": ["This cannot be changed."]})
        if milestone.is_approved:
            raise ValidationError({"milestone": ["An approved milestone cannot be edited."]})
        serializer.save()
        record("milestone.updated", request=request, obj=milestone)
        return Response(serializer.data)

    @extend_schema(request=None, responses=serializers.ProjectMilestoneSerializer)
    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        milestone = services.approve_milestone(milestone=self.get_object(), request=request)
        return Response(self.get_serializer(milestone).data)


class DeliverableViewSet(ProjectChild):
    model = Deliverable
    serializer_class = serializers.DeliverableSerializer
    work_actions = ("create",)

    def extra(self):
        return {"submitted_by": self.request.user}

    @extend_schema(
        request=serializers.ReviewSerializer, responses=serializers.DeliverableSerializer
    )
    @action(detail=True, methods=["post"])
    def review(self, request, pk=None):
        item = self.get_object()
        data = _valid(serializers.ReviewSerializer, request).validated_data
        with transaction.atomic():
            services.lock_open(item.project_id)
            item = Deliverable.objects.get(pk=item.pk)
            if item.status != "submitted":
                raise ValidationError({"status": ["This was already reviewed."]})
            if not data["approved"] and not data["feedback"].strip():
                raise ValidationError({"feedback": ["Say what needs to change."]})
            item.status = "approved" if data["approved"] else "changes_requested"
            item.feedback, item.reviewed_by = data["feedback"], request.user
            item.save()
            # An earlier rejected version with the same title stops blocking completion.
            if item.status == "approved":
                Deliverable.objects.filter(
                    project=item.project, title=item.title, status="changes_requested"
                ).update(status="superseded")
            record(f"deliverable.{item.status}", request=request, obj=item)
        return Response(self.get_serializer(item).data)


class ChangeRequestViewSet(ProjectChild):
    model = ChangeRequest
    serializer_class = serializers.ChangeRequestSerializer

    @extend_schema(
        request=serializers.ReviewSerializer, responses=serializers.ChangeRequestSerializer
    )
    @action(detail=True, methods=["post"])
    def decide(self, request, pk=None):
        item = self.get_object()
        data = _valid(serializers.ReviewSerializer, request).validated_data
        with transaction.atomic():
            project = services.lock_open(item.project_id)
            item = ChangeRequest.objects.get(pk=item.pk)
            if item.status != "requested":
                raise ValidationError({"status": ["This was already decided."]})
            item.status = "approved" if data["approved"] else "rejected"
            item.decided_by = request.user
            item.save()
            before = str(project.budget_amount)
            if data["approved"]:
                project.budget_amount += item.extra_cost
                project.save(update_fields=["budget_amount", "updated_at"])
            record(
                f"change.{item.status}",
                request=request,
                obj=item,
                before={"budget": before},
                after={"budget": str(project.budget_amount)},
            )
        return Response(self.get_serializer(item).data)
