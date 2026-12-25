from django.conf import settings
from django.db import models

from apps.common.models import BaseModel

USER = settings.AUTH_USER_MODEL


def money(**kwargs):
    return models.DecimalField(max_digits=14, decimal_places=2, default=0, **kwargs)


class InvoiceCounter(models.Model):
    year = models.PositiveIntegerField(primary_key=True)
    last = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.year}: {self.last}"


class Invoice(BaseModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        ISSUED = "issued"
        PARTIALLY_PAID = "partially_paid"
        PAID = "paid"
        VOID = "void"

    # Assigned at issue, so deleted or abandoned drafts leave no gaps.
    number = models.CharField(max_length=20, unique=True, null=True, blank=True)
    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT, related_name="invoices")
    project = models.ForeignKey(
        "projects.Project",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="invoices",
    )
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.DRAFT)
    currency = models.CharField(max_length=3, default="PKR")
    issue_date = models.DateField(null=True, blank=True)
    due_date = models.DateField()
    subtotal = money()
    tax_total = money()
    total = money()
    amount_paid = money()
    notes = models.TextField(blank=True)
    void_reason = models.CharField(max_length=300, blank=True)
    # Billing details as they were at issue.
    bill_to = models.JSONField(null=True, blank=True)
    created_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return self.number or f"Draft {self.pk}"


class InvoiceLine(BaseModel):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField(default=0)
    description = models.CharField(max_length=500)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    unit_price = money()
    tax_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    line_total = money()

    class Meta:
        ordering = ("position",)

    def __str__(self):
        return self.description


class Payment(BaseModel):
    """Never edited or deleted. A mistake is reversed, and both stay on record."""

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="payments")
    amount = money()
    paid_on = models.DateField()
    method = models.CharField(max_length=40)
    reference = models.CharField(max_length=120, blank=True)
    note = models.CharField(max_length=300, blank=True)
    idempotency_key = models.CharField(max_length=80)
    is_reversed = models.BooleanField(default=False)
    reversal_reason = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("-paid_on", "-created_at")
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "idempotency_key"], name="payment_once_per_key"
            )
        ]

    def __str__(self):
        return f"{self.invoice}: {self.amount}"


class Expense(BaseModel):
    project = models.ForeignKey(
        "projects.Project",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="expenses",
    )
    category = models.CharField(max_length=80)
    description = models.CharField(max_length=500)
    amount = money()
    currency = models.CharField(max_length=3, default="PKR")
    spent_on = models.DateField()
    reference = models.CharField(max_length=120, blank=True)
    is_void = models.BooleanField(default=False)
    recorded_by = models.ForeignKey(USER, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ("-spent_on", "-created_at")

    def __str__(self):
        return f"{self.category}: {self.currency} {self.amount}"
