from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.crm.models import Deal
from apps.proposals.services import today

from .models import (
    ChangeRequest,
    Deliverable,
    Milestone,
    Project,
    SupportWindow,
    Task,
    WorkLog,
)

User = get_user_model()


def _users():
    return User.objects.filter(is_active=True)


class SupportWindowSerializer(serializers.ModelSerializer):
    is_active = serializers.SerializerMethodField()

    class Meta:
        model = SupportWindow
        fields = ("starts_on", "ends_on", "scope", "is_active")

    def get_is_active(self, window) -> bool:
        return window.starts_on <= today() <= window.ends_on


class ProjectSerializer(serializers.ModelSerializer):
    deal = serializers.PrimaryKeyRelatedField(queryset=Deal.objects.all())
    # Plain field so that repeating a create is not rejected as a duplicate.
    name = serializers.CharField(max_length=200, required=False)
    manager = serializers.PrimaryKeyRelatedField(queryset=_users(), required=False)
    members = serializers.PrimaryKeyRelatedField(queryset=_users(), many=True, required=False)
    start_date = serializers.DateField(required=False)
    status = serializers.ChoiceField(choices=["active", "on_hold", "cancelled"], required=False)
    client_name = serializers.CharField(source="client.name", read_only=True)
    support_window = SupportWindowSerializer(read_only=True)

    class Meta:
        model = Project
        fields = "__all__"
        read_only_fields = (
            "client",
            "services",
            "budget_amount",
            "currency",
            "completed_on",
        )

    def to_representation(self, project):
        data = super().to_representation(project)
        request = self.context.get("request")
        if request and not request.user.has_code("projects.manage"):
            for field in ("budget_amount", "currency", "deal"):
                data.pop(field)
        return data


class ProjectMilestoneSerializer(serializers.ModelSerializer):
    class Meta:
        model = Milestone
        fields = "__all__"
        read_only_fields = ("is_approved", "approved_by", "approved_at")


class TaskSerializer(serializers.ModelSerializer):
    assignee = serializers.PrimaryKeyRelatedField(
        queryset=_users(), required=False, allow_null=True
    )
    depends_on = serializers.PrimaryKeyRelatedField(
        queryset=Task.objects.all(), many=True, required=False
    )

    class Meta:
        model = Task
        fields = "__all__"
        read_only_fields = ("project",)


class WorkLogSerializer(serializers.ModelSerializer):
    minutes = serializers.IntegerField(min_value=1, max_value=1440)
    worked_on = serializers.DateField(required=False)

    class Meta:
        model = WorkLog
        fields = "__all__"
        read_only_fields = ("task", "user")

    def validate_worked_on(self, value):
        if value > today():
            raise serializers.ValidationError("This date is in the future.")
        return value


class DeliverableSerializer(serializers.ModelSerializer):
    class Meta:
        model = Deliverable
        fields = "__all__"
        read_only_fields = ("status", "feedback", "submitted_by", "reviewed_by")


class ChangeRequestSerializer(serializers.ModelSerializer):
    extra_cost = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, required=False
    )

    class Meta:
        model = ChangeRequest
        fields = "__all__"
        read_only_fields = ("status", "decided_by")


class ReviewSerializer(serializers.Serializer):
    approved = serializers.BooleanField()
    feedback = serializers.CharField(required=False, allow_blank=True, default="")


class CompleteSerializer(serializers.Serializer):
    delivered_on = serializers.DateField(required=False, default=None)
