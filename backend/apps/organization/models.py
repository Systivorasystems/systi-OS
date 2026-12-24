from django.db import models

from apps.common.models import BaseModel


class CompanyProfile(BaseModel):
    name = models.CharField(max_length=150)
    website = models.URLField(blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)
    timezone = models.CharField(max_length=60, default="Asia/Karachi")
    currency = models.CharField(max_length=3, default="PKR")

    def __str__(self):
        return self.name
