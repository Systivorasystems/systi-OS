from decimal import Decimal

from django.contrib.auth import get_user_model
from rest_framework import serializers

from apps.proposals.services import today

from .models import MaintenanceLog, MaintenancePlan, Ticket, TicketComment


class TicketSerializer(serializers.ModelSerializer):
    owner = serializers.PrimaryKeyRelatedField(
        queryset=get_user_model().objects.filter(is_active=True),
        required=False,
        allow_null=True,
    )
    reported_on = serializers.DateField(required=False)
    coverage = serializers.ChoiceField(choices=Ticket.Coverage.choices, required=False)

    class Meta:
        model = Ticket
        fields = "__all__"
        read_only_fields = ("first_response_at", "resolved_at")

    def validate_reported_on(self, value):
        if value > today():
            raise serializers.ValidationError("This date is in the future.")
        return value

    def validate(self, attrs):
        def value(name):
            return attrs.get(name, getattr(self.instance, name, None))

        if self.instance:
            for name in ("client", "project", "reported_on"):
                if name in attrs and attrs[name] != getattr(self.instance, name):
                    raise serializers.ValidationError({name: ["This cannot be changed."]})
        project, deliverable = value("project"), value("deliverable")
        if project and project.client_id != value("client").pk:
            raise serializers.ValidationError({"project": ["Another client's project."]})
        if deliverable and (not project or deliverable.project_id != project.pk):
            raise serializers.ValidationError({"deliverable": ["Not in this project."]})
        if "coverage" in attrs and not attrs.get("coverage_reason", "").strip():
            raise serializers.ValidationError(
                {"coverage_reason": ["Say why you are setting the coverage."]}
            )
        status = value("status")
        if status in ("resolved", "closed") and not (value("resolution") or "").strip():
            raise serializers.ValidationError({"resolution": ["Describe the resolution."]})
        return attrs


class CommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = TicketComment
        fields = ("id", "author", "body", "is_internal", "created_at")
        read_only_fields = ("author",)


class PlanSerializer(serializers.ModelSerializer):
    amount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal(0), required=False
    )

    class Meta:
        model = MaintenancePlan
        fields = "__all__"

    def validate(self, attrs):
        def value(name):
            return attrs.get(name, getattr(self.instance, name, None))

        if value("renews_on") <= value("starts_on"):
            raise serializers.ValidationError({"renews_on": ["Must be after the start."]})
        return attrs


class MaintenanceLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = MaintenanceLog
        fields = "__all__"
        read_only_fields = ("plan", "performed_by")

    def validate_performed_on(self, value):
        if value > today():
            raise serializers.ValidationError("This date is in the future.")
        return value
