from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import F, Sum
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.proposals.services import today

from .models import Invoice, InvoiceCounter, InvoiceLine, Payment

OPEN = ("issued", "partially_paid")


def _fail(field, message):
    raise ValidationError({field: [message]})


def cents(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def lock(invoice_id):
    return Invoice.objects.select_for_update().get(pk=invoice_id)


@transaction.atomic
def save_invoice(*, invoice, data, lines, request):
    """Creates a draft (invoice=None) or edits one."""
    if invoice:
        invoice = lock(invoice.pk)
        if invoice.status != "draft":
            _fail("status", "An issued invoice cannot be edited. Void it and make a new one.")
    action = "invoice.updated" if invoice else "invoice.created"
    before = {"total": str(invoice.total)} if invoice else None
    invoice = invoice or Invoice(created_by=request.user)
    for field, value in data.items():
        setattr(invoice, field, value)
    if invoice.project and invoice.project.client_id != invoice.client_id:
        _fail("project", "This project belongs to another client.")
    invoice.save()
    if lines is not None:
        invoice.lines.all().delete()
        InvoiceLine.objects.bulk_create(
            InvoiceLine(
                invoice=invoice,
                position=position,
                line_total=cents(line.get("quantity", 1) * line["unit_price"]),
                **line,
            )
            for position, line in enumerate(lines, start=1)
        )
    stored = list(invoice.lines.all())
    invoice.subtotal = sum((line.line_total for line in stored), Decimal(0))
    # Tax is rounded per line, then added up.
    invoice.tax_total = sum(
        (cents(line.line_total * line.tax_rate / 100) for line in stored), Decimal(0)
    )
    invoice.total = invoice.subtotal + invoice.tax_total
    invoice.save()
    record(action, request=request, obj=invoice, before=before, after={"total": str(invoice.total)})
    return invoice


@transaction.atomic
def issue(*, invoice, request):
    invoice = lock(invoice.pk)
    if invoice.status in (*OPEN, "paid"):
        return invoice  # Safe to repeat.
    if invoice.status != "draft":
        _fail("status", "Only a draft can be issued.")
    if invoice.total <= 0:
        _fail("lines", "Add at least one priced line.")
    issue_date = today()
    if invoice.due_date < issue_date:
        _fail("due_date", "The due date has passed.")
    InvoiceCounter.objects.get_or_create(year=issue_date.year)
    counter = InvoiceCounter.objects.select_for_update().get(year=issue_date.year)
    counter.last += 1
    counter.save()
    client = invoice.client
    invoice.number = f"INV-{issue_date.year}-{counter.last:04d}"
    invoice.status, invoice.issue_date = "issued", issue_date
    invoice.bill_to = {
        "name": client.billing_name or client.name,
        "email": client.billing_email,
        "address": client.billing_address,
    }
    invoice.save()
    record("invoice.issued", request=request, obj=invoice, after={"number": invoice.number})
    return invoice


@transaction.atomic
def void(*, invoice, reason, request):
    invoice = lock(invoice.pk)
    if invoice.status == "void":
        return invoice
    if invoice.amount_paid:
        _fail("status", "Reverse its payments first.")
    before = {"status": invoice.status}
    invoice.status, invoice.void_reason = "void", reason
    invoice.save()
    record("invoice.voided", request=request, obj=invoice, before=before, after={"reason": reason})
    return invoice


def _apply_paid(invoice):
    paid = invoice.payments.filter(is_reversed=False).aggregate(n=Sum("amount"))["n"]
    invoice.amount_paid = paid or Decimal(0)
    if invoice.amount_paid >= invoice.total:
        invoice.status = "paid"
    else:
        invoice.status = "partially_paid" if invoice.amount_paid else "issued"
    invoice.save()


@transaction.atomic
def add_payment(*, invoice, key, data, request):
    """Returns (payment, created). The same key never records money twice."""
    invoice = lock(invoice.pk)
    if existing := invoice.payments.filter(idempotency_key=key).first():
        if existing.amount != data["amount"]:
            _fail("idempotency_key", "This key was used for a different amount.")
        return existing, False
    if invoice.status not in OPEN:
        _fail("invoice", "Payments can only be added to an open, issued invoice.")
    if data["amount"] > invoice.total - invoice.amount_paid:
        _fail("amount", "This is more than the outstanding balance.")
    if data["paid_on"] > today():
        _fail("paid_on", "This date is in the future.")
    payment = Payment.objects.create(
        invoice=invoice, idempotency_key=key, recorded_by=request.user, **data
    )
    _apply_paid(invoice)
    record(
        "payment.recorded",
        request=request,
        obj=payment,
        after={"amount": str(payment.amount), "invoice": invoice.number},
    )
    return payment, True


@transaction.atomic
def reverse_payment(*, payment, reason, request):
    invoice = lock(payment.invoice_id)
    payment = Payment.objects.get(pk=payment.pk)
    if payment.is_reversed:
        return payment
    payment.is_reversed, payment.reversal_reason = True, reason
    payment.save()
    _apply_paid(invoice)
    record("payment.reversed", request=request, obj=payment, after={"reason": reason})
    return payment


def overdue(invoices):
    return invoices.filter(status__in=OPEN, due_date__lt=today())


def summary(invoices, expenses):
    """Per currency, never added across currencies.

    invoiced  = subtotal (without tax) of issued invoices that are not void
    billed    = total (with tax) of the same invoices
    collected = unreversed payments on them
    outstanding = billed - collected
    margin    = invoiced - expenses. Staff time is NOT included.
    """
    rows = defaultdict(lambda: defaultdict(Decimal))
    live = invoices.exclude(status__in=("draft", "void"))
    for row in (
        live.values("currency")
        .annotate(invoiced=Sum("subtotal"), billed=Sum("total"), collected=Sum("amount_paid"))
        .order_by()
    ):
        rows[row["currency"]].update({k: row[k] for k in ("invoiced", "billed", "collected")})
    for row in (
        overdue(invoices)
        .values("currency")
        .annotate(amount=Sum(F("total") - F("amount_paid")))
        .order_by()
    ):
        rows[row["currency"]]["overdue"] = row["amount"]
    for row in (
        expenses.filter(is_void=False).values("currency").annotate(amount=Sum("amount")).order_by()
    ):
        rows[row["currency"]]["expenses"] = row["amount"]
    result = []
    for currency, values in sorted(rows.items()):
        values["outstanding"] = values["billed"] - values["collected"]
        values["margin"] = values["invoiced"] - values["expenses"]
        keys = ("invoiced", "billed", "collected", "outstanding", "overdue", "expenses", "margin")
        result.append({"currency": currency, **{k: str(cents(values[k])) for k in keys}})
    return result
