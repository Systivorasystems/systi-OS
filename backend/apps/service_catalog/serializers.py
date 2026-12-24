from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.text import slugify
from rest_framework import serializers

from . import models

LIST_FIELDS = (
    "stages",
    "milestones",
    "checklist",
    "ideal_industries",
    "buyer_personas",
    "opportunity_signals",
    "disqualifying_signals",
    "deliverable_types",
    "discovery_questions",
    "portfolio_references",
)


class CatalogSerializer(serializers.ModelSerializer):
    def build_field(self, name, info, model_class, depth):
        if name in LIST_FIELDS:
            return serializers.ListField, {"child": serializers.CharField(), "required": False}
        return super().build_field(name, info, model_class, depth)


def simple(model_class):
    meta = type("Meta", (), {"model": model_class, "fields": "__all__"})
    return type(f"{model_class.__name__}Serializer", (CatalogSerializer,), {"Meta": meta})


CapabilitySerializer = simple(models.Capability)
TechnologySerializer = simple(models.Technology)
DeliveryTemplateSerializer = simple(models.DeliveryTemplate)
PackageSerializer = simple(models.ServicePackage)


class ServiceSerializer(CatalogSerializer):
    slug = serializers.SlugField(required=False, max_length=140)

    class Meta:
        model = models.Service
        fields = "__all__"

    def validate(self, attrs):
        if not self.instance and not attrs.get("slug"):
            attrs["slug"] = slugify(attrs["name"])
            if models.Service.objects.filter(slug=attrs["slug"]).exists():
                raise serializers.ValidationError({"slug": ["This slug is already used."]})
        new_model = attrs.get("pricing_model")
        if self.instance and new_model:
            for rule in self.instance.price_rules.all():
                try:
                    models.check_amounts(new_model, rule.min_amount, rule.max_amount)
                except DjangoValidationError as error:
                    raise serializers.ValidationError({"pricing_model": error.messages}) from error
        return attrs


class PriceRuleSerializer(CatalogSerializer):
    class Meta:
        model = models.ServicePriceRule
        fields = "__all__"

    def validate(self, attrs):
        fields = [f.name for f in models.ServicePriceRule._meta.fields]
        current = {f: getattr(self.instance, f) for f in fields} if self.instance else {}
        rule = models.ServicePriceRule(**{**current, **attrs})
        try:
            rule.clean()
        except DjangoValidationError as error:
            raise serializers.ValidationError({"non_field_errors": error.messages}) from error
        return attrs
