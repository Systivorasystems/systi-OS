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

    class Meta:
        ordering = ("name",)

    def __str__(self):
        return self.name
