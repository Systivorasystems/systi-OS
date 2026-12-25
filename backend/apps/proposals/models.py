from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Money(models.DecimalField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("max_digits", 14)
        kwargs.setdefault("decimal_places", 2)
        kwargs.setdefault("default", 0)
        super().__init__(*args, **kwargs)


class ProposalTemplate(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    introduction = models.TextField(blank=True)
    scope = models.TextField(blank=True)
    deliverables = models.TextField(blank=True)
    assumptions = models.TextField(blank=True)
    exclusions = models.TextField(blank=True)
    timeline = models.TextField(blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class NumberCounter(models.Model):
    year = models.PositiveIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.year}: {self.last}"


class Proposal(BaseModel):
    number = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=200)
    deal = models.ForeignKey("crm.Deal", on_delete=models.PROTECT, related_name="proposals")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.number} {self.title}"


class ProposalVersion(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"
        SENT = "sent"
        ACCEPTED = "accepted"
        REJECTED = "rejected"
        EXPIRED = "expired"
        SUPERSEDED = "superseded"

    proposal = models.ForeignKey(Proposal, on_delete=models.PROTECT, related_name="versions")
    number = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    introduction = models.TextField(blank=True)
    scope = models.TextField(blank=True)
    deliverables = models.TextField(blank=True)
    milestones = models.JSONField(default=list, blank=True)
    assumptions = models.TextField(blank=True)
    exclusions = models.TextField(blank=True)
    timeline = models.TextField(blank=True)
    payment_schedule = models.JSONField(default=list, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    currency = models.CharField(max_length=3, default="PKR")
    discount = Money()
    subtotal = Money()
    tax_total = Money()
    total = Money()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True)
    # Company and client details as they were at approval.
    parties = models.JSONField(null=True, blank=True)

    class Meta:
        ordering = ("-number",)
        constraints = [
            models.UniqueConstraint(fields=["proposal", "number"], name="proposal_version_once")
        ]

    def __str__(self):
        return f"{self.proposal.number} v{self.number}"


class ProposalLineItem(BaseModel):
    version = models.ForeignKey(ProposalVersion, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    service = models.ForeignKey(
        "service_catalog.Service", null=True, blank=True, on_delete=models.PROTECT
    )
    package = models.ForeignKey(
        "service_catalog.ServicePackage", null=True, blank=True, on_delete=models.PROTECT
    )
    description = models.CharField(max_length=500)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = Money()
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    line_total = Money()
    # The catalog price rule as it was when this line was saved.
    price_snapshot = models.JSONField(null=True, blank=True)
    flag = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ("position",)

    def __str__(self):
        return self.description
