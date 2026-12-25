from rest_framework import serializers

from apps.crm.models import Contact
from apps.leads.models import Lead

from . import drafting
from .models import Campaign, EmailTemplate, Message, Suppression


class TemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = EmailTemplate
        fields = "__all__"

    def validate_subject(self, value):
        return drafting.check_template(value)

    def validate_body(self, value):
        return drafting.check_template(value)


class CampaignSerializer(serializers.ModelSerializer):
    class Meta:
        model = Campaign
        fields = "__all__"
        read_only_fields = ("created_by",)

    def validate(self, attrs):
        def value(name):
            fallback = getattr(self.instance, name) if self.instance else None
            default = Campaign._meta.get_field(name).get_default()
            return attrs.get(name, fallback if self.instance else default)

        if value("send_start_hour") >= value("send_end_hour"):
            raise serializers.ValidationError({"send_end_hour": ["Must be after the start."]})
        if value("max_follow_ups") and not value("follow_up_template"):
            raise serializers.ValidationError({"follow_up_template": ["Choose a template."]})
        if value("follow_up_days") < 1:
            raise serializers.ValidationError({"follow_up_days": ["Must be at least 1."]})
        return attrs


class MessageSerializer(serializers.ModelSerializer):
    evidence = serializers.SerializerMethodField()

    class Meta:
        model = Message
        fields = "__all__"
        read_only_fields = [
            f.name for f in Message._meta.fields if f.name not in ("subject", "body")
        ]

    def get_evidence(self, message) -> list:
        return [
            {"claim": item.claim, "source_url": item.source_url} for item in message.evidence.all()
        ]


class DraftItemSerializer(serializers.Serializer):
    lead = serializers.PrimaryKeyRelatedField(queryset=Lead.objects.select_related("business"))
    contact = serializers.PrimaryKeyRelatedField(
        queryset=Contact.objects.all(), required=False, allow_null=True
    )


class DraftsSerializer(serializers.Serializer):
    recipients = DraftItemSerializer(many=True, allow_empty=False, max_length=100)


class ApproveSerializer(serializers.Serializer):
    messages = serializers.ListField(
        child=serializers.UUIDField(), allow_empty=False, max_length=100
    )


class OutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["replied", "bounced", "complaint", "opt_out"])


class SuppressionSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()

    class Meta:
        model = Suppression
        fields = "__all__"
