from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.common.models import BaseModel


class Named(BaseModel):
    name = models.CharField(max_length=120, unique=True)

    class Meta:
        abstract = True
        ordering = ("name",)

    def __str__(self):
        return self.name


class Capability(Named):
    class Meta(Named.Meta):
        verbose_name_plural = "capabilities"


class Technology(Named):
    class Meta(Named.Meta):
        verbose_name_plural = "technologies"


class DeliveryTemplate(Named):
    description = models.TextField(blank=True)
    stages = models.JSONField(default=list, blank=True)
    milestones = models.JSONField(default=list, blank=True)
    checklist = models.JSONField(default=list, blank=True)
    acceptance_criteria = models.TextField(blank=True)
    support_terms = models.TextField(blank=True)


class PricingModel(models.TextChoices):
    DISCOVERY = "discovery", "Discovery required"
    FIXED = "fixed", "Fixed"
    RANGE = "range", "Range"
    HOURLY = "hourly", "Hourly"


class Service(Named):
    slug = models.SlugField(max_length=140, unique=True)
    short_description = models.CharField(max_length=255, blank=True)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=80, blank=True)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL
    )
    active = models.BooleanField(default=True)
    pricing_model = models.CharField(
        max_length=12, choices=PricingModel.choices, default=PricingModel.DISCOVERY
    )
    capabilities = models.ManyToManyField(Capability, blank=True)
    technologies = models.ManyToManyField(Technology, blank=True)
    delivery_template = models.ForeignKey(
        DeliveryTemplate, null=True, blank=True, on_delete=models.PROTECT
    )
    ideal_industries = models.JSONField(default=list, blank=True)
    buyer_personas = models.JSONField(default=list, blank=True)
    targeting_notes = models.TextField(blank=True)
    opportunity_signals = models.JSONField(default=list, blank=True)
    disqualifying_signals = models.JSONField(default=list, blank=True)
    deliverable_types = models.JSONField(default=list, blank=True)
    discovery_questions = models.JSONField(default=list, blank=True)
    exclusions = models.TextField(blank=True)
    portfolio_references = models.JSONField(default=list, blank=True)

    def clean(self):
        if self.pk and self.price_rules.exists():
            for rule in self.price_rules.all():
                check_amounts(self.pricing_model, rule.min_amount, rule.max_amount)


class ServicePackage(BaseModel):
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="packages")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(fields=["service", "name"], name="package_unique_per_service")
        ]

    def __str__(self):
        return f"{self.service}: {self.name}"


def check_amounts(pricing_model, low, high):
    if pricing_model == PricingModel.DISCOVERY:
        raise ValidationError("A discovery-required service cannot have price rules.")
    if low is None or low <= 0:
        raise ValidationError("A minimum amount above zero is required.")
    if pricing_model == PricingModel.FIXED and high != low:
        raise ValidationError("Fixed pricing needs equal minimum and maximum amounts.")
    if pricing_model == PricingModel.RANGE and (high is None or high <= low):
        raise ValidationError("A range needs a maximum above the minimum.")
    if high is not None and high < low:
        raise ValidationError("Maximum cannot be below minimum.")


class ServicePriceRule(BaseModel):
    service = models.ForeignKey(Service, on_delete=models.PROTECT, related_name="price_rules")
    package = models.ForeignKey(ServicePackage, null=True, blank=True, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3, default="PKR")
    min_amount = models.DecimalField(max_digits=14, decimal_places=2)
    max_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    requires_approval = models.BooleanField(default=True)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.service} {self.currency} {self.min_amount}"

    def clean(self):
        if not self.service_id:
            return
        check_amounts(self.service.pricing_model, self.min_amount, self.max_amount)
        if self.package and self.package.service_id != self.service_id:
            raise ValidationError("The package belongs to another service.")
        if self.tax_rate is not None and not 0 <= self.tax_rate <= 100:
            raise ValidationError("Tax rate must be between 0 and 100.")
