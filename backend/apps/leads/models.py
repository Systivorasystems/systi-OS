from django.conf import settings
from django.db import models
from django.utils import timezone

from apps.common.models import BaseModel

from . import normalize


class LeadSource(BaseModel):
    class Kind(models.TextChoices):
        MANUAL = "manual", "Manual entry"
        CSV = "csv", "CSV import"
        PROVIDER = "provider", "Data provider"

    name = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=10, choices=Kind.choices, default=Kind.MANUAL)
    terms_notes = models.TextField(blank=True)

    def __str__(self):
        return self.name


class Business(BaseModel):
    name = models.CharField(max_length=200)
    normalized_name = models.CharField(max_length=200, editable=False, db_index=True)
    website_url = models.URLField(max_length=500, blank=True)
    normalized_domain = models.CharField(max_length=255, editable=False, db_index=True)
    phone = models.CharField(max_length=40, blank=True)
    normalized_phone = models.CharField(max_length=40, editable=False, db_index=True)
    public_email = models.EmailField(blank=True, db_index=True)
    industry = models.CharField(max_length=120, blank=True)
    city = models.CharField(max_length=120, blank=True)
    country = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=300, blank=True)
    source = models.ForeignKey(LeadSource, on_delete=models.PROTECT)
    source_reference = models.CharField(max_length=500, blank=True)

    class Meta:
        verbose_name_plural = "businesses"

    def save(self, *args, **kwargs):
        self.normalized_name = normalize.name(self.name)
        self.normalized_domain = normalize.domain(self.website_url)
        self.normalized_phone = normalize.phone(self.phone)
        self.public_email = self.public_email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Lead(BaseModel):
    class Status(models.TextChoices):
        NEW = "new"
        RESEARCHING = "researching"
        QUALIFIED = "qualified"
        REJECTED = "rejected"
        NURTURE = "nurture"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"

    business = models.ForeignKey(Business, on_delete=models.PROTECT, related_name="leads")
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="owned_leads",
    )
    status = models.CharField(
        max_length=12, choices=Status.choices, default=Status.NEW, db_index=True
    )
    priority = models.CharField(max_length=6, choices=Priority.choices, default=Priority.NORMAL)
    qualification_reason = models.TextField(blank=True)
    next_action_at = models.DateTimeField(null=True, blank=True)
    do_not_contact = models.BooleanField(default=False)
    tags = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"{self.business} ({self.status})"


class LeadEvidence(BaseModel):
    lead = models.ForeignKey(Lead, on_delete=models.PROTECT, related_name="evidence")
    evidence_type = models.CharField(max_length=60)
    claim = models.TextField()
    source_url = models.URLField(max_length=500, blank=True)
    observed_at = models.DateTimeField(default=timezone.now)
    confidence = models.DecimalField(max_digits=3, decimal_places=2, default=1)
    is_hypothesis = models.BooleanField(default=False)

    class Meta:
        ordering = ("-observed_at",)
        verbose_name_plural = "lead evidence"

    def __str__(self):
        return f"{self.evidence_type}: {self.claim[:60]}"
