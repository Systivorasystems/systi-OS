from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.models import BaseModel


class PipelineStage(BaseModel):
    class Kind(models.TextChoices):
        OPEN = "open"
        WON = "won"
        LOST = "lost"

    name = models.CharField(max_length=60, unique=True)
    position = models.PositiveSmallIntegerField(default=0)
    kind = models.CharField(max_length=4, choices=Kind.choices, default=Kind.OPEN)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("position", "name")

    def __str__(self):
        return self.name


class Contact(BaseModel):
    business = models.ForeignKey(
        "leads.Business", on_delete=models.PROTECT, related_name="contacts"
    )
    name = models.CharField(max_length=150)
    role = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    source = models.CharField(max_length=200)
    verification_status = models.CharField(
        max_length=10,
        choices=[("unverified", "Unverified"), ("verified", "Verified"), ("invalid", "Invalid")],
        default="unverified",
    )

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["business", "email"],
                condition=~models.Q(email=""),
                name="contact_email_per_business",
            )
        ]

    def __str__(self):
        return self.name


class Deal(BaseModel):
    title = models.CharField(max_length=200)
    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="deals")
    client = models.ForeignKey(
        "clients.Client", null=True, blank=True, on_delete=models.PROTECT, related_name="deals"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="deals"
    )
    stage = models.ForeignKey(PipelineStage, on_delete=models.PROTECT, related_name="deals")
    contacts = models.ManyToManyField(Contact, blank=True)
    services = models.ManyToManyField("service_catalog.Service", blank=True)
    expected_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="PKR")
    confidence = models.PositiveSmallIntegerField(default=0)
    expected_close_date = models.DateField(null=True, blank=True)
    next_action = models.CharField(max_length=255, blank=True)
    lost_reason = models.TextField(blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    # False once won or lost. Backs the "one open deal per lead" rule in the database.
    is_open = models.BooleanField(default=True, editable=False)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["lead"], condition=models.Q(is_open=True), name="one_open_deal_per_lead"
            ),
            models.CheckConstraint(
                condition=models.Q(expected_value__gte=0), name="deal_value_not_negative"
            ),
            models.CheckConstraint(
                condition=models.Q(confidence__lte=100), name="deal_confidence_max_100"
            ),
        ]

    def __str__(self):
        return self.title


class Activity(BaseModel):
    class Kind(models.TextChoices):
        NOTE = "note"
        CALL = "call"
        EMAIL = "email"
        MEETING = "meeting"
        STAGE_CHANGE = "stage_change"

    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="activities")
    deal = models.ForeignKey(
        Deal, null=True, blank=True, on_delete=models.PROTECT, related_name="activities"
    )
    contact = models.ForeignKey(
        Contact, null=True, blank=True, on_delete=models.PROTECT, related_name="activities"
    )
    kind = models.CharField(max_length=12, choices=Kind.choices)
    summary = models.TextField()
    occurred_at = models.DateTimeField(default=timezone.now)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)

    class Meta:
        ordering = ("-occurred_at", "-created_at")
        verbose_name_plural = "activities"

    def __str__(self):
        return f"{self.kind}: {self.summary[:60]}"
