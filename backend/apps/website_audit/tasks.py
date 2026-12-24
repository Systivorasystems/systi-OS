import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from apps.leads import normalize
from apps.leads.models import LeadEvidence

from . import analysis, matching
from .models import AuditFinding, ServiceMatch, WebsiteAudit

logger = logging.getLogger(__name__)
NOTE = "HTML checks only: JavaScript is not run and loading speed is not measured."


@shared_task(soft_time_limit=200, time_limit=240)
def run_audit(audit_id: str):
    # Claim the audit so a message delivered twice does nothing the second time.
    claimed = WebsiteAudit.objects.filter(pk=audit_id, status="pending").update(
        status="running", updated_at=timezone.now()
    )
    if not claimed:
        return
    try:
        item = WebsiteAudit.objects.get(pk=audit_id)
        if normalize.domain(item.url):
            findings, facts = analysis.audit(item.url)
        else:
            detail = "No website of its own is on record (empty or a shared social page)."
            findings = [analysis.finding("no_website", "fail", detail, item.url)]
            facts = {"final_url": "", "pages_checked": 0, "wordpress": False}
        _save(item, findings, facts)
    except Exception:
        logger.exception("Audit failed: %s", audit_id)
        WebsiteAudit.objects.filter(pk=audit_id).update(status="failed", finished_at=timezone.now())
        raise


@transaction.atomic
def _save(item, findings, facts):
    now = timezone.now()
    for data in findings:
        AuditFinding.objects.create(
            audit=item,
            check_code=data["check"],
            outcome=data["outcome"],
            detail=data["detail"],
            page_url=data["page_url"],
            observed_at=now,
        )
        if data["outcome"] == "fail":
            LeadEvidence.objects.create(
                lead_id=item.lead_id,
                evidence_type=f"website_audit.{data['check']}",
                claim=data["detail"],
                source_url=data["page_url"],
                observed_at=now,
            )
    for service, score, reasons in matching.match(findings, facts["wordpress"]):
        ServiceMatch.objects.create(audit=item, service=service, score=score, reasons=reasons)
    item.status = "completed"
    item.final_url = facts["final_url"]
    item.pages_checked = facts["pages_checked"]
    item.finished_at = now
    item.save()
