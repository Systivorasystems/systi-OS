from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class WebsiteAudit(BaseModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        RUNNING = "running"
        COMPLETED = "completed"
        FAILED = "failed"

    lead = models.ForeignKey("leads.Lead", on_delete=models.PROTECT, related_name="audits")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    url = models.URLField(max_length=500, blank=True)
    final_url = models.URLField(max_length=500, blank=True)
    pages_checked = models.PositiveSmallIntegerField(default=0)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.url or 'no website'} ({self.status})"


class AuditFinding(BaseModel):
    class Outcome(models.TextChoices):
        PASS = "pass"
        FAIL = "fail"
        UNKNOWN = "unknown"

    audit = models.ForeignKey(WebsiteAudit, on_delete=models.CASCADE, related_name="findings")
    check_code = models.CharField(max_length=40)
    outcome = models.CharField(max_length=7, choices=Outcome.choices)
    detail = models.TextField()
    page_url = models.URLField(max_length=500, blank=True)
    observed_at = models.DateTimeField()

    class Meta:
        ordering = ("created_at",)

    def __str__(self):
        return f"{self.check_code}: {self.outcome}"


class ServiceMatch(BaseModel):
    audit = models.ForeignKey(WebsiteAudit, on_delete=models.CASCADE, related_name="matches")
    service = models.ForeignKey("service_catalog.Service", on_delete=models.PROTECT)
    score = models.PositiveSmallIntegerField()
    reasons = models.JSONField(default=list)

    class Meta:
        ordering = ("-score",)

    def __str__(self):
        return f"{self.service} ({self.score})"
