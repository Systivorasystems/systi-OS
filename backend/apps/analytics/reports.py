"""Read-only, company-wide reports. Money is grouped by currency and never added across."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.db.models import (
    Avg,
    Count,
    DecimalField,
    DurationField,
    ExpressionWrapper,
    F,
    Max,
    Min,
    Q,
    Sum,
)
from django.db.models.functions import Coalesce, TruncMonth

from apps.crm.models import Deal
from apps.finance.models import Expense, Invoice, Payment
from apps.finance.services import OPEN, cents
from apps.leads.models import Lead
from apps.organization.models import CompanyProfile
from apps.outreach.models import Message
from apps.projects.models import Deliverable, Project, Task, WorkLog
from apps.proposals.models import ProposalVersion
from apps.proposals.services import today
from apps.support.models import Ticket

LIST_LIMIT = 100
UNFINISHED = ("active", "on_hold")


@dataclass
class Params:
    start: object
    end: object
    days: int = 14

    def datetimes(self):
        """The date range as moments, using the company's timezone."""
        profile = CompanyProfile.objects.first()
        zone = ZoneInfo(profile.timezone if profile else "Asia/Karachi")
        first = datetime.combine(self.start, time.min, zone)
        after = datetime.combine(self.end + timedelta(days=1), time.min, zone)
        return first, after


def _money(value):
    return str(cents(value or 0))


def _percent(part, whole):
    return round(part * 100 / whole, 1) if whole else None


def _hours(duration):
    return round(duration.total_seconds() / 3600, 1) if duration is not None else None


def _weighted():
    return Sum(
        ExpressionWrapper(
            F("expected_value") * F("confidence") / Decimal(100),
            output_field=DecimalField(max_digits=20, decimal_places=4),
        )
    )


def _deal_totals(*group):
    rows = (
        Deal.objects.filter(is_open=True)
        .values(*group)
        .annotate(deals=Count("id"), value=Sum("expected_value"), weighted=_weighted())
        .order_by(*group)
    )
    return [
        {**row, "value": _money(row["value"]), "weighted": _money(row["weighted"])} for row in rows
    ]


def pipeline(params):
    rows = _deal_totals("stage__position", "stage__name", "currency")
    for row in rows:
        row["stage"] = row.pop("stage__name")
        row.pop("stage__position")
    return {"rows": rows}


def forecast(params):
    """Open deals by expected close month. "weighted" is value multiplied by confidence."""
    month = TruncMonth("expected_close_date")
    rows = (
        Deal.objects.filter(is_open=True)
        .annotate(month=month)
        .values("month", "currency")
        .annotate(deals=Count("id"), value=Sum("expected_value"), weighted=_weighted())
        .order_by("month", "currency")
    )
    return {
        "rows": [
            {
                "month": row["month"].strftime("%Y-%m") if row["month"] else None,
                "currency": row["currency"],
                "deals": row["deals"],
                "value": _money(row["value"]),
                "weighted": _money(row["weighted"]),
            }
            for row in rows
        ]
    }


def _closed_deals(params):
    first, after = params.datetimes()
    return Deal.objects.filter(is_open=False, closed_at__gte=first, closed_at__lt=after)


def win_rate(params):
    counts = {
        "won": Count("id", filter=Q(stage__kind="won")),
        "lost": Count("id", filter=Q(stage__kind="lost")),
    }
    total = _closed_deals(params).aggregate(**counts)
    owners = (
        _closed_deals(params).values("owner__email").annotate(**counts).order_by("owner__email")
    )

    def rate(row):
        return _percent(row["won"], row["won"] + row["lost"])

    return {
        **total,
        "win_rate_percent": rate(total),
        "by_owner": [
            {
                "owner": row["owner__email"],
                "won": row["won"],
                "lost": row["lost"],
                "win_rate_percent": rate(row),
            }
            for row in owners
        ],
    }


def sales_cycle(params):
    """Days from deal creation to Won."""
    length = ExpressionWrapper(F("closed_at") - F("created_at"), output_field=DurationField())
    row = (
        _closed_deals(params)
        .filter(stage__kind="won")
        .aggregate(deals=Count("id"), average=Avg(length), fastest=Min(length), slowest=Max(length))
    )

    def days(duration):
        return round(duration.total_seconds() / 86400, 1) if duration is not None else None

    return {
        "won_deals": row["deals"],
        "average_days": days(row["average"]),
        "fastest_days": days(row["fastest"]),
        "slowest_days": days(row["slowest"]),
    }


def stalled(days):
    """Open deals with no activity for `days` days, longest silent first."""
    profile = CompanyProfile.objects.first()
    zone = ZoneInfo(profile.timezone if profile else "Asia/Karachi")
    cutoff = datetime.combine(today() - timedelta(days=days - 1), time.min, zone)
    return (
        Deal.objects.filter(is_open=True)
        .annotate(last_activity=Coalesce(Max("activities__occurred_at"), "created_at"))
        .filter(last_activity__lt=cutoff)
        .order_by("last_activity")
    )


def stalled_deals(params):
    deals = stalled(params.days)
    return {
        "days_without_activity": params.days,
        "count": deals.count(),
        "rows": [
            {
                "id": str(deal.pk),
                "title": deal.title,
                "owner": deal.owner.email,
                "stage": deal.stage.name,
                "currency": deal.currency,
                "value": _money(deal.expected_value),
                "last_activity": deal.last_activity.isoformat(),
            }
            for deal in deals.select_related("owner", "stage")[:LIST_LIMIT]
        ],
    }


def lead_funnel(params):
    """Leads created in the range."""
    first, after = params.datetimes()
    leads = Lead.objects.filter(created_at__gte=first, created_at__lt=after)
    total = leads.count()
    won = leads.filter(deals__stage__kind="won").distinct().count()
    return {
        "total": total,
        "won": won,
        "conversion_percent": _percent(won, total),
        "by_status": list(leads.values("status").annotate(leads=Count("id")).order_by("status")),
        "by_source": [
            {"source": row["business__source__name"], "leads": row["leads"]}
            for row in leads.values("business__source__name")
            .annotate(leads=Count("id"))
            .order_by("business__source__name")
        ],
    }


def outreach(params):
    """Messages sent in the range, per campaign."""
    first, after = params.datetimes()
    rows = (
        Message.objects.filter(sent_at__gte=first, sent_at__lt=after)
        .values("campaign_id", "campaign__name")
        .annotate(
            sent=Count("id"),
            replied=Count("id", filter=Q(status="replied")),
            bounced=Count("id", filter=Q(status="bounced")),
        )
        .order_by("campaign__name", "campaign_id")
    )
    return {
        "rows": [
            {
                "campaign": row["campaign__name"],
                "sent": row["sent"],
                "replied": row["replied"],
                "bounced": row["bounced"],
                "reply_percent": _percent(row["replied"], row["sent"]),
            }
            for row in rows
        ]
    }


def proposals(params):
    """Proposal versions sent in the range, by their status now."""
    first, after = params.datetimes()
    sent = ProposalVersion.objects.filter(sent_at__gte=first, sent_at__lt=after)
    by_status = {
        row["status"]: row["n"] for row in sent.values("status").annotate(n=Count("id")).order_by()
    }
    accepted = by_status.get("accepted", 0)
    decided = accepted + by_status.get("rejected", 0) + by_status.get("expired", 0)
    return {
        "sent": sum(by_status.values()),
        "by_status": by_status,
        "acceptance_percent": _percent(accepted, decided),
        "accepted_value": [
            {"currency": row["currency"], "value": _money(row["value"])}
            for row in sent.filter(status="accepted")
            .values("currency")
            .annotate(value=Sum("total"))
            .order_by("currency")
        ],
    }


def overdue_tasks():
    return Task.objects.filter(project__status="active", due_date__lt=today()).exclude(
        status="done"
    )


def delivery(params):
    """Health of active and on-hold projects."""
    now = today()
    projects = Project.objects.filter(status__in=UNFINISHED).select_related("manager")

    def per_project(queryset, **counts):
        rows = (
            queryset.filter(project__status__in=UNFINISHED)
            .values("project_id")
            .annotate(**counts)
            .order_by()
        )
        return {row["project_id"]: row for row in rows}

    tasks = per_project(
        Task.objects.exclude(status="done"),
        open=Count("id"),
        overdue=Count("id", filter=Q(due_date__lt=now)),
        blocked=Count("id", filter=Q(status="blocked")),
    )
    reviews = per_project(Deliverable.objects.filter(status="submitted"), waiting=Count("id"))
    rows = []
    for project in projects.order_by(F("due_date").asc(nulls_last=True)):
        task = tasks.get(project.pk, {})
        rows.append(
            {
                "id": str(project.pk),
                "name": project.name,
                "status": project.status,
                "manager": project.manager.email,
                "due_date": project.due_date,
                "is_late": bool(project.due_date and project.due_date < now),
                "open_tasks": task.get("open", 0),
                "overdue_tasks": task.get("overdue", 0),
                "blocked_tasks": task.get("blocked", 0),
                "deliverables_waiting": reviews.get(project.pk, {}).get("waiting", 0),
            }
        )
    return {"rows": rows}


def workload(params):
    """Open tasks now, and time logged in the range, per person."""
    people = defaultdict(
        lambda: {"open_tasks": 0, "overdue_tasks": 0, "estimate_minutes": 0, "logged_minutes": 0}
    )
    open_tasks = (
        Task.objects.filter(project__status="active", assignee__isnull=False)
        .exclude(status="done")
        .values("assignee__email")
        .annotate(
            open=Count("id"),
            overdue=Count("id", filter=Q(due_date__lt=today())),
            estimate=Sum("estimate_minutes"),
        )
        .order_by()
    )
    for row in open_tasks:
        people[row["assignee__email"]].update(
            open_tasks=row["open"],
            overdue_tasks=row["overdue"],
            estimate_minutes=row["estimate"],
        )
    logged = (
        WorkLog.objects.filter(worked_on__range=(params.start, params.end))
        .values("user__email")
        .annotate(minutes=Sum("minutes"))
        .order_by()
    )
    for row in logged:
        people[row["user__email"]]["logged_minutes"] = row["minutes"]
    return {"rows": [{"user": email, **values} for email, values in sorted(people.items())]}


def unanswered_tickets():
    return Ticket.objects.filter(
        status__in=("open", "in_progress"), first_response_at__isnull=True, reported_on__lt=today()
    )


def support(params):
    """Tickets reported in the range. "unanswered" counts every ticket waiting now."""
    tickets = Ticket.objects.filter(reported_on__range=(params.start, params.end))
    response = ExpressionWrapper(
        F("first_response_at") - F("created_at"), output_field=DurationField()
    )
    resolution = ExpressionWrapper(F("resolved_at") - F("created_at"), output_field=DurationField())
    times = tickets.aggregate(response=Avg(response), resolution=Avg(resolution))

    def grouped(field):
        return list(tickets.values(field).annotate(tickets=Count("id")).order_by(field))

    return {
        "total": tickets.count(),
        "by_status": grouped("status"),
        "by_priority": grouped("priority"),
        "average_first_response_hours": _hours(times["response"]),
        "average_resolution_hours": _hours(times["resolution"]),
        "unanswered": unanswered_tickets().count(),
    }


def receivables(params):
    """Unpaid issued invoices by how many days they are past due."""
    now = today()
    balance = F("total") - F("amount_paid")

    def due_between(oldest, newest):
        return Q(due_date__gte=now - timedelta(days=oldest)) & Q(
            due_date__lte=now - timedelta(days=newest)
        )

    buckets = {
        "not_due": Q(due_date__gte=now),
        "days_1_30": due_between(30, 1),
        "days_31_60": due_between(60, 31),
        "days_61_90": due_between(90, 61),
        "over_90": Q(due_date__lt=now - timedelta(days=90)),
    }
    open_invoices = Invoice.objects.filter(status__in=OPEN)
    currencies = (
        open_invoices.values("currency")
        .annotate(
            outstanding=Sum(balance),
            **{name: Sum(balance, filter=where) for name, where in buckets.items()},
        )
        .order_by("currency")
    )
    clients = (
        open_invoices.values("client_id", "client__name", "currency")
        .annotate(outstanding=Sum(balance))
        .order_by("currency", "-outstanding")[:LIST_LIMIT]
    )
    return {
        "currencies": [
            {
                "currency": row["currency"],
                **{name: _money(row[name]) for name in ("outstanding", *buckets)},
            }
            for row in currencies
        ],
        "by_client": [
            {
                "client": row["client__name"],
                "currency": row["currency"],
                "outstanding": _money(row["outstanding"]),
            }
            for row in clients
        ],
    }


def revenue(params):
    """Money received and spent per month. Reversed payments and void expenses are left out."""
    months = defaultdict(lambda: {"collected": Decimal(0), "expenses": Decimal(0)})
    payments = (
        Payment.objects.filter(is_reversed=False, paid_on__range=(params.start, params.end))
        .annotate(month=TruncMonth("paid_on"))
        .values("month", "invoice__currency")
        .annotate(amount=Sum("amount"))
        .order_by()
    )
    for row in payments:
        months[row["month"], row["invoice__currency"]]["collected"] = row["amount"]
    expenses = (
        Expense.objects.filter(is_void=False, spent_on__range=(params.start, params.end))
        .annotate(month=TruncMonth("spent_on"))
        .values("month", "currency")
        .annotate(amount=Sum("amount"))
        .order_by()
    )
    for row in expenses:
        months[row["month"], row["currency"]]["expenses"] = row["amount"]
    return {
        "rows": [
            {
                "month": month.strftime("%Y-%m"),
                "currency": currency,
                "collected": _money(values["collected"]),
                "expenses": _money(values["expenses"]),
                "net_cash": _money(values["collected"] - values["expenses"]),
            }
            for (month, currency), values in sorted(months.items())
        ]
    }


def profitability(params):
    """Per project, all time. Invoiced is without tax. Staff time is shown but not costed."""
    money = defaultdict(lambda: {"invoiced": Decimal(0), "expenses": Decimal(0)})
    invoices = (
        Invoice.objects.exclude(status__in=("draft", "void"))
        .filter(project__isnull=False)
        .values("project_id", "currency")
        .annotate(amount=Sum("subtotal"))
        .order_by()
    )
    for row in invoices:
        money[row["project_id"], row["currency"]]["invoiced"] = row["amount"]
    expenses = (
        Expense.objects.filter(is_void=False, project__isnull=False)
        .values("project_id", "currency")
        .annotate(amount=Sum("amount"))
        .order_by()
    )
    for row in expenses:
        money[row["project_id"], row["currency"]]["expenses"] = row["amount"]
    ids = {project_id for project_id, _ in money}
    names = dict(Project.objects.filter(pk__in=ids).values_list("pk", "name"))
    minutes = dict(
        WorkLog.objects.filter(task__project_id__in=ids)
        .values("task__project_id")
        .annotate(total=Sum("minutes"))
        .order_by()
        .values_list("task__project_id", "total")
    )
    rows = [
        {
            "id": str(project_id),
            "project": names[project_id],
            "currency": currency,
            "invoiced": _money(values["invoiced"]),
            "expenses": _money(values["expenses"]),
            "margin": _money(values["invoiced"] - values["expenses"]),
            "margin_percent": _percent(values["invoiced"] - values["expenses"], values["invoiced"]),
            "logged_hours": round(minutes.get(project_id, 0) / 60, 1),
        }
        for (project_id, currency), values in money.items()
    ]
    return {"rows": sorted(rows, key=lambda row: (row["project"], row["currency"]))}


SALES, FINANCE = "analytics.view", "analytics.view_finance"
REPORTS = {
    "pipeline": (pipeline, SALES),
    "forecast": (forecast, SALES),
    "win-rate": (win_rate, SALES),
    "sales-cycle": (sales_cycle, SALES),
    "stalled-deals": (stalled_deals, SALES),
    "lead-funnel": (lead_funnel, SALES),
    "outreach": (outreach, SALES),
    "proposals": (proposals, SALES),
    "delivery": (delivery, SALES),
    "workload": (workload, SALES),
    "support": (support, SALES),
    "receivables": (receivables, FINANCE),
    "revenue": (revenue, FINANCE),
    "profitability": (profitability, FINANCE),
}
