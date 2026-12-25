from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Kind(models.TextChoices):
    TASK_OVERDUE = "task_overdue", "Overdue tasks"
    INVOICE_OVERDUE = "invoice_overdue", "Overdue invoices"
    SUPPORT_WINDOW = "support_window", "Support windows ending"
    MAINTENANCE_RENEWAL = "maintenance_renewal", "Maintenance renewals"
    TICKET_UNANSWERED = "ticket_unanswered", "Unanswered tickets"
    WEEKLY_BRIEFING = "weekly_briefing", "Weekly briefing"


class Notification(BaseModel):
    class EmailStatus(models.TextChoices):
        NONE = "none"
        PENDING = "pending"
        SENT = "sent"
        FAILED = "failed"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications"
    )
    kind = models.CharField(max_length=20, choices=Kind.choices)
    title = models.CharField(max_length=250)
    body = models.TextField(blank=True)
    # The same reminder is never created twice for one person.
    dedupe_key = models.CharField(max_length=120)
    in_app = models.BooleanField(default=True)
    read_at = models.DateTimeField(null=True, blank=True)
    email_status = models.CharField(
        max_length=7, choices=EmailStatus.choices, default=EmailStatus.NONE, db_index=True
    )
    email_attempts = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(fields=["user", "dedupe_key"], name="notification_once")
        ]
        indexes = [models.Index(fields=["user", "read_at"], name="notification_unread")]

    def __str__(self):
        return f"{self.user}: {self.title}"


class NotificationPreference(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    in_app = models.BooleanField(default=True)
    email = models.BooleanField(default=False)

    class Meta:
        ordering = ("kind",)
        constraints = [
            models.UniqueConstraint(fields=["user", "kind"], name="preference_once_per_kind")
        ]

    def __str__(self):
        return f"{self.user}: {self.kind}"
