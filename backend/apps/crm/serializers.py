from rest_framework import serializers

from apps.leads.models import Business, Lead
from apps.service_catalog.models import Service

from .models import Activity, Contact, Deal, PipelineStage


class StageSerializer(serializers.ModelSerializer):
    class Meta:
        model = PipelineStage
        fields = ("id", "name", "position", "kind", "is_active")

    def validate_kind(self, value):
        if self.instance and value != self.instance.kind:
            raise serializers.ValidationError("A stage's kind cannot be changed.")
        return value


class ContactSerializer(serializers.ModelSerializer):
    business = serializers.PrimaryKeyRelatedField(queryset=Business.objects.all())

    class Meta:
        model = Contact
        fields = "__all__"
        validators = []

    def validate_email(self, value):
        return value.strip().lower()

    def validate_business(self, value):
        if self.instance and value != self.instance.business:
            raise serializers.ValidationError("A contact's business cannot be changed.")
        return value

    def validate(self, attrs):
        business = attrs.get("business") or self.instance.business
        email = attrs.get("email", self.instance.email if self.instance else "")
        others = Contact.objects.filter(business=business, email=email)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if email and others.exists():
            raise serializers.ValidationError({"email": ["This contact already exists."]})
        return attrs


class DealSerializer(serializers.ModelSerializer):
    lead = serializers.PrimaryKeyRelatedField(queryset=Lead.objects.all())
    services = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=Service.objects.filter(active=True)
    )
    contacts = serializers.PrimaryKeyRelatedField(
        many=True, required=False, queryset=Contact.objects.all()
    )
    expected_value = serializers.DecimalField(
        max_digits=14, decimal_places=2, min_value=0, required=False
    )
    confidence = serializers.IntegerField(min_value=0, max_value=100, required=False)
    currency = serializers.RegexField(r"^[A-Za-z]{3}$", required=False)
    business_name = serializers.CharField(source="lead.business.name", read_only=True)
    stage_name = serializers.CharField(source="stage.name", read_only=True)

    class Meta:
        model = Deal
        exclude = ("is_open",)
        read_only_fields = ("client", "owner", "stage", "lost_reason", "closed_at")

    def validate_currency(self, value):
        return value.upper()

    def validate(self, attrs):
        if self.instance:
            if attrs.get("lead", self.instance.lead) != self.instance.lead:
                raise serializers.ValidationError({"lead": ["A deal's lead cannot be changed."]})
            business_id = self.instance.lead.business_id
            if any(c.business_id != business_id for c in attrs.get("contacts", [])):
                raise serializers.ValidationError(
                    {"contacts": ["Contacts must belong to the lead's business."]}
                )
        return attrs


class StageChangeSerializer(serializers.Serializer):
    stage = serializers.PrimaryKeyRelatedField(queryset=PipelineStage.objects.all())
    lost_reason = serializers.CharField(required=False, allow_blank=True, default="")


class ActivitySerializer(serializers.ModelSerializer):
    kind = serializers.ChoiceField(choices=["note", "call", "email", "meeting"])
    lead = serializers.PrimaryKeyRelatedField(queryset=Lead.objects.all(), required=False)

    class Meta:
        model = Activity
        fields = "__all__"
        read_only_fields = ("created_by",)

    def validate(self, attrs):
        deal, lead = attrs.get("deal"), attrs.get("lead")
        if deal:
            if lead and lead.pk != deal.lead_id:
                raise serializers.ValidationError({"lead": ["This is not the deal's lead."]})
            attrs["lead"] = lead = deal.lead
        if not lead:
            raise serializers.ValidationError({"lead": ["Give a lead or a deal."]})
        contact = attrs.get("contact")
        if contact and contact.business_id != lead.business_id:
            raise serializers.ValidationError({"contact": ["Contact is from another business."]})
        return attrs
