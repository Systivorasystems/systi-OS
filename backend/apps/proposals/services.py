from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.audit.services import record
from apps.crm.models import Deal
from apps.organization.models import CompanyProfile
from apps.service_catalog.models import ServicePriceRule

from .models import NumberCounter, Proposal, ProposalLineItem, ProposalVersion

TEXT_FIELDS = (
    "introduction",
    "scope",
    "deliverables",
    "assumptions",
    "exclusions",
    "timeline",
)
FIELDS = (*TEXT_FIELDS, "milestones", "payment_schedule", "valid_until", "currency", "discount")
OPEN_STATUSES = ("draft", "approved", "sent")


def _fail(field, message):
    raise ValidationError({field: [message]})


def money(value):
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def today():
    profile = CompanyProfile.objects.first()
    zone = ZoneInfo(profile.timezone if profile else "Asia/Karachi")
    return timezone.now().astimezone(zone).date()


def _line(item, currency, position):
    service, package = item.get("service"), item.get("package")
    if package and (not service or package.service_id != service.pk):
        _fail("lines", "A package must belong to the line's service.")
    rule = None
    if service:
        rule = (
            ServicePriceRule.objects.filter(service=service, package=package, currency=currency)
            .order_by("-created_at")
            .first()
        )
    price = item.get("unit_price")
    if price is None:
        if not rule or service.pricing_model != "fixed":
            _fail("lines", f"Line {position}: enter a unit price.")
        price = rule.min_amount
    tax = item.get("tax_rate")
    if tax is None:
        tax = rule.tax_rate if rule else Decimal(0)
    flag, snapshot = "", None
    if not service:
        flag = "custom_line"
    elif not rule:
        flag = "no_price_rule"
    else:
        snapshot = {
            "rule": str(rule.pk),
            "pricing_model": service.pricing_model,
            "currency": rule.currency,
            "min": str(rule.min_amount),
            "max": str(rule.max_amount) if rule.max_amount is not None else None,
            "tax_rate": str(rule.tax_rate),
        }
        if price < rule.min_amount:
            flag = "below_minimum"
        elif rule.max_amount is not None and price > rule.max_amount:
            flag = "above_maximum"
        elif tax < rule.tax_rate:
            flag = "reduced_tax"
    return ProposalLineItem(
        position=position,
        service=service,
        package=package,
        description=item["description"],
        quantity=item.get("quantity", Decimal(1)),
        unit_price=money(price),
        tax_rate=tax,
        line_total=money(price * item.get("quantity", Decimal(1))),
        price_snapshot=snapshot,
        flag=flag,
    )


def _set_lines(version, items):
    lines = [_line(item, version.currency, n) for n, item in enumerate(items, start=1)]
    version.lines.all().delete()
    for line in lines:
        line.version = version
    ProposalLineItem.objects.bulk_create(lines)


def _recalculate(version):
    lines = list(version.lines.all())
    subtotal = sum((line.line_total for line in lines), Decimal(0))
    if version.discount and version.discount >= subtotal:
        _fail("discount", "The discount must be less than the subtotal.")
    # The discount is spread over the lines, so each tax rate applies to the reduced amount.
    share = 1 - version.discount / subtotal if subtotal else Decimal(1)
    tax = sum((line.line_total * line.tax_rate / 100 for line in lines), Decimal(0))
    version.subtotal = money(subtotal)
    version.tax_total = money(tax * share)
    version.total = money(subtotal - version.discount + version.tax_total)
    version.save()


def _snapshot(version):
    return {
        "version": version.number,
        "currency": version.currency,
        "discount": str(version.discount),
        "total": str(version.total),
        "scope": version.scope,
        "lines": [
            [line.description, str(line.quantity), str(line.unit_price), str(line.tax_rate)]
            for line in version.lines.all()
        ],
    }


def _lock(proposal_id):
    """Every change to a proposal or its versions takes this lock first."""
    return Proposal.objects.select_for_update().get(pk=proposal_id)


def _require_open_deal(deal):
    if not deal.is_open:
        _fail("deal", "The deal is closed.")


@transaction.atomic
def create_proposal(*, deal, title, template, data, lines, request):
    _require_open_deal(Deal.objects.select_for_update().get(pk=deal.pk))
    year = today().year
    NumberCounter.objects.get_or_create(year=year)
    counter = NumberCounter.objects.select_for_update().get(year=year)
    counter.last += 1
    counter.save()
    proposal = Proposal.objects.create(
        number=f"PRP-{year}-{counter.last:04d}",
        title=title,
        deal=deal,
        created_by=request.user,
    )
    if template:
        for field in TEXT_FIELDS:
            data.setdefault(field, getattr(template, field))
    data.setdefault("currency", deal.currency)
    version = ProposalVersion.objects.create(
        proposal=proposal, number=1, created_by=request.user, **data
    )
    _set_lines(version, lines)
    _recalculate(version)
    record("proposal.created", request=request, obj=proposal, after=_snapshot(version))
    return proposal


@transaction.atomic
def new_version(*, proposal, data, lines, request):
    proposal = _lock(proposal.pk)
    _require_open_deal(proposal.deal)
    latest = proposal.versions.first()
    if proposal.versions.filter(status="accepted").exists():
        _fail("proposal", "An accepted proposal cannot be revised.")
    values = {field: getattr(latest, field) for field in FIELDS}
    values.update(data)
    if lines is None:
        if values["currency"] != latest.currency:
            _fail("lines", "Give new prices when you change the currency.")
        keys = ("service", "package", "description", "quantity", "unit_price", "tax_rate")
        lines = [{key: getattr(line, key) for key in keys} for line in latest.lines.all()]
    version = ProposalVersion.objects.create(
        proposal=proposal, number=latest.number + 1, created_by=request.user, **values
    )
    _set_lines(version, lines)
    _recalculate(version)
    proposal.versions.exclude(pk=version.pk).filter(status__in=OPEN_STATUSES).update(
        status="superseded", updated_at=timezone.now()
    )
    record("proposal.version_created", request=request, obj=version, after=_snapshot(version))
    return version


@transaction.atomic
def edit_version(*, version, data, lines, request):
    _lock(version.proposal_id)
    version = ProposalVersion.objects.get(pk=version.pk)
    if version.status != "draft":
        _fail("status", "Only a draft can be edited. Create a new version instead.")
    before = _snapshot(version)
    currency_changed = data.get("currency", version.currency) != version.currency
    if currency_changed and lines is None:
        _fail("lines", "Give new prices when you change the currency.")
    for field, value in data.items():
        setattr(version, field, value)
    if lines is not None:
        _set_lines(version, lines)
    _recalculate(version)
    record(
        "proposal.version_edited",
        request=request,
        obj=version,
        before=before,
        after=_snapshot(version),
    )
    return version


@transaction.atomic
def approve(*, version, request):
    proposal = _lock(version.proposal_id)
    version = ProposalVersion.objects.get(pk=version.pk)
    if version.status != "draft":
        _fail("status", "Only a draft can be approved.")
    _require_open_deal(proposal.deal)
    lines = list(version.lines.all())
    if not lines or version.total <= 0:
        _fail("lines", "Add at least one priced line.")
    if not version.scope.strip():
        _fail("scope", "Describe the scope before approval.")
    if not version.valid_until or version.valid_until < today():
        _fail("valid_until", "Set a validity date that has not passed.")
    special = version.discount > 0 or any(
        line.flag in ("below_minimum", "reduced_tax") for line in lines
    )
    if special and not request.user.has_code("proposals.discount"):
        raise PermissionDenied("This version has a discount or a reduced price or tax.")
    profile = CompanyProfile.objects.first()
    business = proposal.deal.lead.business
    version.parties = {
        "company": {
            "name": profile.name if profile else "Systivora Systems",
            "email": profile.email if profile else "",
            "phone": profile.phone if profile else "",
            "website": profile.website if profile else "",
        },
        "client": {"name": business.name, "city": business.city},
        "title": proposal.title,
    }
    version.status, version.approved_by = "approved", request.user
    version.approved_at = timezone.now()
    version.save()
    record("proposal.approved", request=request, obj=version, after=_snapshot(version))
    return version


@transaction.atomic
def set_outcome(*, version, outcome, note, request):
    proposal = _lock(version.proposal_id)
    version = ProposalVersion.objects.get(pk=version.pk)
    if version.status == outcome:
        return version  # Safe to repeat.
    required = "approved" if outcome == "sent" else "sent"
    if version.status != required:
        _fail("outcome", f"The version must be {required} first.")
    if outcome in ("sent", "accepted") and version.valid_until < today():
        _fail("valid_until", "This version has expired. Create a new one.")
    if outcome == "sent":
        version.sent_at = timezone.now()
    else:
        version.decided_at = timezone.now()
        version.decision_note = note
    if outcome == "accepted":
        deal = Deal.objects.select_for_update().get(pk=proposal.deal_id)
        _require_open_deal(deal)
        if ProposalVersion.objects.filter(proposal__deal=deal, status="accepted").exists():
            _fail("outcome", "This deal already has an accepted proposal.")
        before = {"expected_value": str(deal.expected_value), "currency": deal.currency}
        deal.expected_value, deal.currency = version.total, version.currency
        deal.save(update_fields=["expected_value", "currency", "updated_at"])
        deal.services.add(*[line.service for line in version.lines.all() if line.service])
        record(
            "deal.updated",
            request=request,
            obj=deal,
            before=before,
            after={"expected_value": str(version.total), "currency": version.currency},
        )
    version.status = outcome
    version.save()
    record(f"proposal.{outcome}", request=request, obj=version)
    return version


def expire_old_versions():
    return ProposalVersion.objects.filter(
        status__in=("approved", "sent"), valid_until__lt=today()
    ).update(status="expired", updated_at=timezone.now())
