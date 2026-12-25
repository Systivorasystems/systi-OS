from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class AIRequest(BaseModel):
    class Feature(models.TextChoices):
        ASK = "ask"
        LEAD_BRIEF = "lead_brief"

    class Status(models.TextChoices):
        PENDING = "pending"
        COMPLETED = "completed"
        FAILED = "failed"
        NO_SOURCE = "no_source"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    feature = models.CharField(max_length=10, choices=Feature.choices)
    status = models.CharField(max_length=9, choices=Status.choices, default=Status.PENDING)
    provider = models.CharField(max_length=20, blank=True)
    model = models.CharField(max_length=100, blank=True)
    question = models.TextField(blank=True)
    answer = models.TextField(blank=True)
    sources = models.JSONField(default=list, blank=True)
    truncated = models.BooleanField(default=False)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.feature} ({self.status})"
