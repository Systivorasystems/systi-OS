from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Client(BaseModel):
    """One client per business. Onboarding details are added in B8."""

    business = models.OneToOneField(
        "leads.Business", on_delete=models.PROTECT, related_name="client"
    )
    name = models.CharField(max_length=200)
    account_owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="clients"
    )

    billing_name = models.CharField(max_length=200, blank=True)
    billing_email = models.EmailField(blank=True)
    billing_address = models.TextField(blank=True)
    agreement_reference = models.CharField(max_length=200, blank=True)
    communication_preferences = models.TextField(blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name


class OnboardingItem(BaseModel):
    """Checklist entry. Record what access is needed here, never passwords."""

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="onboarding")
    title = models.CharField(max_length=200)
    due_date = models.DateField(null=True, blank=True)
    is_done = models.BooleanField(default=False)
    notes = models.TextField(blank=True)

    class Meta:
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(fields=["client", "title"], name="onboarding_title_once")
        ]

    def __str__(self):
        return self.title


class ClientDocument(BaseModel):
    """A link to a document. File storage is not chosen yet."""

    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=200)
    url = models.URLField(max_length=500)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.title
