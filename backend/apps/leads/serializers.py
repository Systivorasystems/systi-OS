from rest_framework import serializers

from apps.accounts.models import User

from .models import Business, Lead, LeadEvidence, LeadSource


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeadSource
        fields = ("id", "name", "kind", "terms_notes")


class BusinessSerializer(serializers.ModelSerializer):
    class Meta:
        model = Business
        exclude = ("normalized_name", "normalized_domain", "normalized_phone")
        read_only_fields = ("source",)


class LeadSerializer(serializers.ModelSerializer):
    business = BusinessSerializer(read_only=True)
    tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False)

    class Meta:
        model = Lead
        fields = "__all__"
        read_only_fields = ("owner", "status", "qualification_reason")


class LeadCreateSerializer(BusinessSerializer):
    source = serializers.PrimaryKeyRelatedField(queryset=LeadSource.objects.all())

    class Meta(BusinessSerializer.Meta):
        read_only_fields = ()


class EvidenceSerializer(serializers.ModelSerializer):
    confidence = serializers.DecimalField(
        max_digits=3, decimal_places=2, min_value=0, max_value=1, required=False
    )

    class Meta:
        model = LeadEvidence
        exclude = ("lead",)


class AssignSerializer(serializers.Serializer):
    owner = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Lead.Status.choices)
    reason = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["status"] == "rejected" and not attrs["reason"].strip():
            raise serializers.ValidationError({"reason": ["Give a reason for rejecting."]})
        return attrs
