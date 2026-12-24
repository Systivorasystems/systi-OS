from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.clients.models import Client
from apps.leads.models import Lead

from .models import Activity, Deal, PipelineStage


def _fail(field, message):
    raise ValidationError({field: [message]})


@transaction.atomic
def create_deal(*, lead, data, request):
    # The lock makes a double click or a retry wait, then fail cleanly.
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if lead.status != Lead.Status.QUALIFIED:
        _fail("lead", "Only a qualified lead can become a deal.")
    if Deal.objects.filter(lead=lead, is_open=True).exists():
        _fail("lead", "This lead already has an open deal.")
    stage = PipelineStage.objects.filter(kind="open", is_active=True).first()
    if not stage:
        _fail("stage", "No active open stage exists.")
    services = data.pop("services", [])
    contacts = data.pop("contacts", [])
    if any(c.business_id != lead.business_id for c in contacts):
        _fail("contacts", "Contacts must belong to the lead's business.")
    deal = Deal.objects.create(
        lead=lead,
        owner=request.user,
        stage=stage,
        client=Client.objects.filter(business_id=lead.business_id).first(),
        **data,
    )
    deal.services.set(services)
    deal.contacts.set(contacts)
    record("deal.created", request=request, obj=deal, after={"title": deal.title})
    return deal


@transaction.atomic
def change_stage(*, deal, stage, lost_reason, request):
    deal = Deal.objects.select_for_update().get(pk=deal.pk)
    current = PipelineStage.objects.get(pk=deal.stage_id)
    if current.pk == stage.pk:
        return deal  # Retrying the same move changes nothing.
    if current.kind == "won":
        _fail("stage", "A won deal cannot be moved.")
    if not stage.is_active:
        _fail("stage", "This stage is not active.")
    if current.kind == "lost":
        if stage.kind != "open":
            _fail("stage", "Reopen the deal first.")
        Lead.objects.select_for_update().get(pk=deal.lead_id)
        if Deal.objects.filter(lead_id=deal.lead_id, is_open=True).exists():
            _fail("stage", "This lead already has another open deal.")
    if stage.kind == "lost" and not lost_reason.strip():
        _fail("lost_reason", "Give a reason for losing the deal.")

    deal.stage = stage
    deal.is_open = stage.kind == "open"
    deal.closed_at = None if deal.is_open else timezone.now()
    deal.lost_reason = lost_reason if stage.kind == "lost" else ""
    if stage.kind == "won":
        deal.confidence = 100
        deal.client = _client_for(deal, request)
    elif stage.kind == "lost":
        deal.confidence = 0
    deal.save()

    Activity.objects.create(
        lead_id=deal.lead_id,
        deal=deal,
        kind=Activity.Kind.STAGE_CHANGE,
        summary=f"{current.name} -> {stage.name}",
        created_by=request.user,
    )
    record(
        "deal.stage_changed",
        request=request,
        obj=deal,
        before={"stage": current.name},
        after={"stage": stage.name, "lost_reason": deal.lost_reason},
    )
    return deal


def _client_for(deal, request):
    if deal.expected_value <= 0:
        _fail("expected_value", "Set the deal value before marking it won.")
    if not deal.services.exists():
        _fail("services", "Add at least one service before marking it won.")
    business = deal.lead.business
    client, created = Client.objects.get_or_create(
        business=business, defaults={"name": business.name, "account_owner": deal.owner}
    )
    if created:
        record("client.created", request=request, obj=client, after={"deal": str(deal.pk)})
    return client


def summary(deals):
    """Totals are grouped by currency; different currencies are never added together."""
    stages = list(
        deals.values("stage__name", "stage__kind", "currency")
        .annotate(count=Count("id"), value=Sum("expected_value"))
        .order_by("stage__position", "stage__name", "currency")
    )
    won = deals.filter(stage__kind="won").count()
    closed = won + deals.filter(stage__kind="lost").count()
    return {
        "stages": [
            {
                "stage": row["stage__name"],
                "kind": row["stage__kind"],
                "currency": row["currency"],
                "count": row["count"],
                "value": str(row["value"]),
            }
            for row in stages
        ],
        "won": won,
        "closed": closed,
        "win_rate": round(won / closed, 4) if closed else None,
    }
