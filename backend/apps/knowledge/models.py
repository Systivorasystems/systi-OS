from django.conf import settings
from django.db import models

from apps.common.models import BaseModel


class Article(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        APPROVED = "approved"
        ARCHIVED = "archived"

    title = models.CharField(max_length=200)
    category = models.CharField(max_length=80, blank=True)
    body = models.TextField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.DRAFT)
    # Raised on every edit, so an approver can only approve the text they read.
    version = models.PositiveIntegerField(default=1)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    approved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("title",)

    def __str__(self):
        return self.title
