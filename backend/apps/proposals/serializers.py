from decimal import Decimal

from rest_framework import serializers

from apps.crm.models import Deal
from apps.service_catalog.models import Service, ServicePackage

from .models import Proposal, ProposalLineItem, ProposalTemplate, ProposalVersion


class ProposalTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProposalTemplate
        fields = "__all__"


class LineSerializer(serializers.ModelSerializer):
    service = serializers.PrimaryKeyRelatedField(
        queryset=Service.objects.filter(active=True), required=False, allow_null=True
    )
    package = serializers.PrimaryKeyRelatedField(
        queryset=ServicePackage.objects.filter(active=True), required=False, allow_null=True
    )
    quantity = serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), required=False
    )
    unit_price = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, required=False
    )
    tax_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100, required=False
    )

    class Meta:
        model = ProposalLineItem
        fields = (
            "service",
            "package",
            "description",
            "quantity",
            "unit_price",
            "tax_rate",
            "line_total",
            "flag",
            "price_snapshot",
        )
        read_only_fields = ("line_total", "flag", "price_snapshot")


class MilestoneSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    due = serializers.CharField(max_length=100, required=False, allow_blank=True)


class PaymentSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    percent = serializers.IntegerField(min_value=1, max_value=100)


class VersionSerializer(serializers.ModelSerializer):
    lines = LineSerializer(many=True, required=False, max_length=50)
    milestones = MilestoneSerializer(many=True, required=False, max_length=30)
    payment_schedule = PaymentSerializer(many=True, required=False, max_length=12)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    discount = serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=0, required=False
    )

    class Meta:
        model = ProposalVersion
        exclude = ("parties",)
        read_only_fields = (
            "proposal",
            "number",
            "status",
            "subtotal",
            "tax_total",
            "total",
            "created_by",
            "approved_by",
            "approved_at",
            "sent_at",
            "decided_at",
            "decision_note",
        )

    def validate_currency(self, value):
        return value.upper()

    def validate_payment_schedule(self, value):
        if value and sum(item["percent"] for item in value) != 100:
            raise serializers.ValidationError("Percentages must add up to 100.")
        return value


class ProposalSerializer(serializers.ModelSerializer):
    deal = serializers.PrimaryKeyRelatedField(queryset=Deal.objects.all())
    template = serializers.PrimaryKeyRelatedField(
        queryset=ProposalTemplate.objects.all(), required=False, write_only=True
    )
    version = VersionSerializer(write_only=True)
    latest = serializers.SerializerMethodField()

    class Meta:
        model = Proposal
        fields = (
            "id",
            "number",
            "title",
            "deal",
            "template",
            "version",
            "latest",
            "created_at",
        )
        read_only_fields = ("number",)

    def get_latest(self, proposal) -> dict:
        return VersionSerializer(proposal.versions.all()[0]).data


class ProposalOutcomeSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["sent", "accepted", "rejected"])
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
