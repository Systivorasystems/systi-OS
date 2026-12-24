import logging

from celery import shared_task
from django.db import transaction

from apps.leads.serializers import BusinessSerializer
from apps.leads.services import create_lead

from .models import SearchRun

logger = logging.getLogger(__name__)


@shared_task
def run_import(search_run_id: str):
    try:
        with transaction.atomic():
            run = SearchRun.objects.select_for_update().get(pk=search_run_id)
            if run.status != SearchRun.Status.PENDING:
                return  # already processed: safe to deliver twice
            for number, row in enumerate(run.rows, start=2):
                _import_row(run, number, row)
            run.status = SearchRun.Status.COMPLETED
            run.rows = []
            run.save()
    except Exception:
        logger.exception("Import failed: %s", search_run_id)
        SearchRun.objects.filter(pk=search_run_id, status="pending").update(status="failed")
        raise


def _import_row(run, number, row):
    website = row.get("website_url", "")
    if website and "://" not in website:
        row = {**row, "website_url": f"https://{website}"}
    serializer = BusinessSerializer(data=row)
    if not serializer.is_valid():
        run.error_count += 1
        run.report.append({"row": number, "result": "error", "errors": serializer.errors})
        return
    lead, duplicate, similar = create_lead(
        data=dict(serializer.validated_data), source=run.source, actor=run.created_by
    )
    if duplicate:
        run.duplicate_count += 1
        entry = {"row": number, "result": "duplicate", "business": str(duplicate.pk)}
        run.report.append(entry)
        return
    run.created_count += 1
    if similar:
        entry = {"row": number, "result": "possible_duplicate", "business": str(similar.pk)}
        run.report.append(entry)
