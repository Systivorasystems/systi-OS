"""Rule-based reminders and the weekly briefing. No AI is used."""

from datetime import timedelta

from apps.analytics import reports
from apps.finance.models import Invoice
from apps.finance.services import overdue
from apps.projects.models import SupportWindow
from apps.proposals.services import today
from apps.support.models import MaintenancePlan

from .services import notify, users_with_code

WINDOW_DAYS = 7
RENEWAL_DAYS = 30


def _week():
    year, week, _ = today().isocalendar()
    return f"{year}-W{week:02d}"


def task_reminders():
    """To the assignee, or to the project manager when there is no active assignee."""
    made = 0
    for task in reports.overdue_tasks().select_related("assignee", "project__manager"):
        assignee = task.assignee
        made += notify(
            user=assignee if assignee and assignee.is_active else task.project.manager,
            kind="task_overdue",
            key=f"task:{task.pk}:{task.due_date}",
            title=f"Overdue task: {task.title}",
            body=f"Project: {task.project.name}. It was due on {task.due_date}.",
        )
    return made


def invoice_reminders():
    """To people with finance.view. Repeats once a week while the invoice stays unpaid."""
    made = 0
    people = list(users_with_code("finance.view"))
    for invoice in overdue(Invoice.objects.select_related("client")):
        balance = invoice.total - invoice.amount_paid
        for user in people:
            made += notify(
                user=user,
                kind="invoice_overdue",
                key=f"invoice:{invoice.pk}:{_week()}",
                title=f"Overdue invoice: {invoice.number}",
                body=(
                    f"{invoice.client.name} owes {invoice.currency} {balance}. "
                    f"It was due on {invoice.due_date}."
                ),
            )
    return made


def support_reminders():
    made = 0
    now = today()
    windows = SupportWindow.objects.filter(
        ends_on__range=(now, now + timedelta(days=WINDOW_DAYS))
    ).select_related("project__manager")
    for window in windows:
        made += notify(
            user=window.project.manager,
            kind="support_window",
            key=f"window:{window.pk}:{window.ends_on}",
            title=f"Support window ending: {window.project.name}",
            body=f"The bug-fix window ends on {window.ends_on}.",
        )
    plans = MaintenancePlan.objects.filter(
        is_active=True, renews_on__range=(now, now + timedelta(days=RENEWAL_DAYS))
    ).select_related("client__account_owner")
    for plan in plans:
        made += notify(
            user=plan.client.account_owner,
            kind="maintenance_renewal",
            key=f"plan:{plan.pk}:{plan.renews_on}",
            title=f"Maintenance renewal: {plan.client.name}",
            body=f"{plan.name} renews on {plan.renews_on}.",
        )
    return made


def ticket_reminders():
    """To the ticket owner, or to everyone with support.manage when there is none."""
    made = 0
    managers = list(users_with_code("support.manage"))
    for ticket in reports.unanswered_tickets().select_related("owner", "client"):
        owner = ticket.owner
        for user in [owner] if owner and owner.is_active else managers:
            made += notify(
                user=user,
                kind="ticket_unanswered",
                key=f"ticket:{ticket.pk}",
                title=f"Unanswered ticket: {ticket.title}",
                body=f"{ticket.client.name}, reported on {ticket.reported_on}.",
            )
    return made


def daily_reminders():
    return task_reminders() + invoice_reminders() + support_reminders() + ticket_reminders()


def weekly_briefing():
    """Each person gets only the sections their permissions allow."""
    general = [
        f"Overdue tasks: {reports.overdue_tasks().count()}",
        f"Deals with no activity for 14 days: {reports.stalled(14).count()}",
        f"Client tickets with no reply: {reports.unanswered_tickets().count()}",
    ]
    money = [
        f"Outstanding invoices ({row['currency']}): {row['outstanding']}"
        f" (not yet due: {row['not_due']})"
        for row in reports.receivables(None)["currencies"]
    ] or ["Outstanding invoices: none"]
    sales = set(users_with_code("analytics.view"))
    finance = set(users_with_code("analytics.view_finance"))
    made = 0
    for user in sales | finance:
        lines = (general if user in sales else []) + (money if user in finance else [])
        made += notify(
            user=user,
            kind="weekly_briefing",
            key=f"briefing:{_week()}",
            title=f"Weekly briefing, {today():%d %B %Y}",
            body="\n".join(lines),
        )
    return made
