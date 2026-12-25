from django.conf import settings
from django.db import models

from apps.common.models import BaseModel

USER = settings.AUTH_USER_MODEL


class MaintenancePlan(BaseModel):
    client = models.ForeignKey(
        "clients.Client", on_delete=models.PROTECT, related_name="maintenance_plans"
    )
    name = models.CharField(max_length=150)
    scope = models.TextField()
    starts_on = models.DateField()
    renews_on = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    currency = models.CharField(max_length=3, default="PKR")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("renews_on",)

    def __str__(self):
        return f"{self.client}: {self.name}"


class MaintenanceLog(BaseModel):
    class Kind(models.TextChoices):
        BACKUP = "backup"
        UPTIME = "uptime"
        UPDATE = "update"

    plan = models.ForeignKey(MaintenancePlan, on_delete=models.PROTECT, related_name="logs")
    kind = models.CharField(max_length=6, choices=Kind.choices)
    performed_on = models.DateField()
    note = models.CharField(max_length=500)
    performed_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("-performed_on", "-created_at")

    def __str__(self):
        return f"{self.plan}: {self.kind} {self.performed_on}"


class Ticket(BaseModel):
    class Kind(models.TextChoices):
        BUG = "bug"
        FEATURE = "feature"
        CHANGE = "change"
        THIRD_PARTY = "third_party"
        QUESTION = "question"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"
        URGENT = "urgent"

    class Status(models.TextChoices):
        OPEN = "open"
        IN_PROGRESS = "in_progress"
        WAITING = "waiting_client"
        RESOLVED = "resolved"
        CLOSED = "closed"

    class Coverage(models.TextChoices):
        BUG_WINDOW = "bug_window"
        MAINTENANCE = "maintenance"
        OUT_OF_SCOPE = "out_of_scope"

    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="tickets")
    project = models.ForeignKey(
        "projects.Project",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="tickets",
    )
    deliverable = models.ForeignKey(
        "projects.Deliverable", null=True, blank=True, on_delete=models.PROTECT
    )
    release = models.CharField(max_length=80, blank=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    kind = models.CharField(max_length=11, choices=Kind.choices)
    priority = models.CharField(max_length=6, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.OPEN)
    owner = models.ForeignKey(
        USER, null=True, blank=True, on_delete=models.PROTECT, related_name="tickets"
    )
    reported_on = models.DateField()
    coverage = models.CharField(max_length=12, choices=Coverage.choices)
    # Filled when a person overrides the automatic coverage.
    coverage_reason = models.CharField(max_length=300, blank=True)
    first_response_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution = models.TextField(blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.title


class TicketComment(BaseModel):
    ticket = models.ForeignKey(Ticket, on_delete=models.PROTECT, related_name="comments")
    author = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")
    body = models.TextField()
    # A reply to the client counts as the first response; an internal note does not.
    is_internal = models.BooleanField(default=True)

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return self.body[:60]
