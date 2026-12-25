from django.conf import settings
from django.core.validators import MaxValueValidator
from django.db import models

from apps.common.models import BaseModel


class EmailTemplate(BaseModel):
    name = models.CharField(max_length=120, unique=True)
    subject = models.CharField(max_length=200)
    body = models.TextField()

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class Campaign(BaseModel):
    name = models.CharField(max_length=150)
    template = models.ForeignKey(EmailTemplate, on_delete=models.PROTECT, related_name="+")
    follow_up_template = models.ForeignKey(
        EmailTemplate, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    max_follow_ups = models.PositiveSmallIntegerField(default=0, validators=[MaxValueValidator(3)])
    follow_up_days = models.PositiveSmallIntegerField(default=4)
    follow_ups_need_approval = models.BooleanField(default=True)
    send_start_hour = models.PositiveSmallIntegerField(
        default=9, validators=[MaxValueValidator(23)]
    )
    send_end_hour = models.PositiveSmallIntegerField(default=18, validators=[MaxValueValidator(24)])
    weekdays_only = models.BooleanField(default=True)
    is_paused = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="campaigns"
    )

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.name


class Message(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"
        SENDING = "sending"
        SENT = "sent"
        FAILED = "failed"
        BOUNCED = "bounced"
        REPLIED = "replied"
        CANCELLED = "cancelled"

    campaign = models.ForeignKey(Campaign, on_delete=models.PROTECT, related_name="messages")
    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="messages")
    contact = models.ForeignKey(
        "crm.Contact", null=True, blank=True, on_delete=models.PROTECT, related_name="messages"
    )
    step = models.PositiveSmallIntegerField(default=0)
    recipient = models.EmailField()
    subject = models.CharField(max_length=200)
    body = models.TextField()
    evidence = models.ManyToManyField("leads.LeadEvidence", blank=True)
    status = models.CharField(
        max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    # Set only when someone asks to send; approval alone never sends.
    scheduled_for = models.DateTimeField(null=True, blank=True, db_index=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)
    error = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["campaign", "lead", "step"], name="one_message_per_campaign_step"
            )
        ]

    def __str__(self):
        return f"{self.recipient}: {self.subject}"


class Suppression(BaseModel):
    class Reason(models.TextChoices):
        OPT_OUT = "opt_out"
        BOUNCE = "bounce"
        COMPLAINT = "complaint"
        MANUAL = "manual"

    email = models.EmailField(unique=True)
    reason = models.CharField(max_length=10, choices=Reason.choices, default=Reason.MANUAL)
    note = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class WebhookEvent(BaseModel):
    """Remembers provider events so that a repeated delivery changes nothing."""

    event_id = models.CharField(max_length=200, unique=True)
    kind = models.CharField(max_length=20)

    def __str__(self):
        return f"{self.kind} {self.event_id}"
