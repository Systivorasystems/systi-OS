from django.db.models import Q
from django.utils import timezone

from apps.projects.models import SupportWindow
from apps.projects.services import visible_projects

from .models import MaintenancePlan, Ticket


def coverage_for(*, client, project, kind, reported_on):
    """A suggestion from stored dates. A person can override it with a reason."""
    if kind == "bug" and project:
        if SupportWindow.objects.filter(
            project=project, starts_on__lte=reported_on, ends_on__gte=reported_on
        ).exists():
            return "bug_window"
    if kind in ("bug", "question"):
        if MaintenancePlan.objects.filter(
            client=client,
            is_active=True,
            starts_on__lte=reported_on,
            renews_on__gte=reported_on,
        ).exists():
            return "maintenance"
    return "out_of_scope"


def visible_tickets(user):
    tickets = Ticket.objects.all()
    if user.has_code("support.view_all"):
        return tickets
    return tickets.filter(
        Q(owner=user) | Q(project__in=visible_projects(user)) | Q(client__account_owner=user)
    )


def stamp_status(ticket):
    if ticket.status in ("resolved", "closed"):
        ticket.resolved_at = ticket.resolved_at or timezone.now()
    else:
        ticket.resolved_at = None
