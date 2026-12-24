from difflib import SequenceMatcher

from django.db import connection, transaction
from django.db.models import Q
from rest_framework.exceptions import ValidationError

from apps.audit.services import record

from . import normalize
from .models import Business, Lead

TRANSITIONS = {
    "new": {"researching", "qualified", "rejected", "nurture"},
    "researching": {"qualified", "rejected", "nurture"},
    "qualified": {"researching", "rejected", "nurture"},
    "rejected": {"researching"},
    "nurture": {"researching", "qualified", "rejected"},
}


def find_duplicates(data):
    """Return (exact_match, similar_match). Exact means same domain, email or phone."""
    query = Q(pk__in=[])
    if domain := normalize.domain(data.get("website_url", "")):
        query |= Q(normalized_domain=domain)
    if email := data.get("public_email", "").strip().lower():
        query |= Q(public_email=email)
    if phone := normalize.phone(data.get("phone", "")):
        query |= Q(normalized_phone=phone)
    if exact := Business.objects.filter(query).first():
        return exact, None
    wanted = normalize.name(data["name"])
    same_city = Business.objects.filter(city__iexact=data.get("city", ""))
    for business in same_city.only("id", "normalized_name").iterator():
        if SequenceMatcher(None, wanted, business.normalized_name).ratio() >= 0.9:
            return None, business
    return None, None


@transaction.atomic
def create_lead(*, data, source, actor=None, request=None, owner=None):
    """Returns (lead, duplicate_business, similar_business). Lead is None for duplicates."""
    with connection.cursor() as cursor:
        # One writer at a time, so two imports cannot both insert the same business.
        cursor.execute("SELECT pg_advisory_xact_lock(hashtext('leads.create'))")
    exact, similar = find_duplicates(data)
    if exact:
        return None, exact, None
    business = Business.objects.create(source=source, **data)
    lead = Lead.objects.create(business=business, owner=owner)
    record("lead.created", request=request, actor=actor, obj=lead, after={"name": business.name})
    return lead, None, similar


@transaction.atomic
def change_status(lead, status, reason, request):
    lead = Lead.objects.select_for_update().get(pk=lead.pk)
    if status not in TRANSITIONS[lead.status]:
        raise ValidationError({"status": [f"Cannot move from {lead.status} to {status}."]})
    before = {"status": lead.status}
    lead.status = status
    lead.qualification_reason = reason
    lead.save(update_fields=["status", "qualification_reason", "updated_at"])
    record(
        "lead.status_changed",
        request=request,
        obj=lead,
        before=before,
        after={"status": status, "reason": reason},
    )
    return lead
