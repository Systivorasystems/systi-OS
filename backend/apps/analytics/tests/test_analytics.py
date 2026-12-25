from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.analytics.reports import REPORTS
from apps.clients.models import Client
from apps.crm.models import Deal, PipelineStage
from apps.finance.models import Expense, Invoice, Payment
from apps.leads.models import Business, Lead, LeadSource
from apps.outreach.models import Campaign, EmailTemplate, Message
from apps.projects.models import Project, Task, WorkLog
from apps.proposals.models import Proposal, ProposalVersion
from apps.proposals.services import today
from apps.support.models import Ticket

pytestmark = pytest.mark.django_db
BASE = "/api/v1/analytics/"


def make(email="a@example.com", codes=("analytics.view", "analytics.view_finance")):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    api = APIClient()
    api.force_authenticate(user)
    return user, api


@pytest.fixture
def world():
    """One won deal with a project and money, and one open deal."""
    user, api = make()
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha", source=source)
    client = Client.objects.create(business=business, name="Alpha", account_owner=user)
    lead = Lead.objects.create(business=business, status="qualified")
    won = Deal.objects.create(
        title="Won",
        lead=lead,
        client=client,
        owner=user,
        stage=PipelineStage.objects.get(name="Won"),
        expected_value=1000,
        is_open=False,
        closed_at=timezone.now(),
    )
    open_deal = Deal.objects.create(
        title="Open",
        lead=lead,
        owner=user,
        stage=PipelineStage.objects.get(name="Proposal"),
        expected_value=500,
        confidence=40,
        expected_close_date=today(),
    )
    Deal.objects.filter(pk=open_deal.pk).update(created_at=timezone.now() - timedelta(days=30))
    project = Project.objects.create(
        client=client, deal=won, name="Site", manager=user, start_date=today()
    )
    task = Task.objects.create(
        project=project, title="Build", assignee=user, due_date=today() - timedelta(days=2)
    )
    WorkLog.objects.create(task=task, user=user, worked_on=today(), minutes=90)
    invoice = Invoice.objects.create(
        number="INV-1",
        client=client,
        project=project,
        status="partially_paid",
        issue_date=today() - timedelta(days=60),
        due_date=today() - timedelta(days=45),
        subtotal=800,
        total=800,
        amount_paid=300,
        created_by=user,
    )
    Payment.objects.create(
        invoice=invoice,
        amount=300,
        paid_on=today(),
        method="bank",
        idempotency_key="k",
        recorded_by=user,
    )
    Expense.objects.create(
        project=project,
        category="hosting",
        description="x",
        amount=100,
        spent_on=today(),
        recorded_by=user,
    )
    template = EmailTemplate.objects.create(name="t", subject="s", body="b")
    campaign = Campaign.objects.create(name="c", template=template, created_by=user)
    Message.objects.create(
        campaign=campaign,
        lead=lead,
        recipient="x@example.com",
        subject="s",
        body="b",
        status="replied",
        sent_at=timezone.now(),
    )
    proposal = Proposal.objects.create(number="P-1", title="p", deal=won, created_by=user)
    ProposalVersion.objects.create(
        proposal=proposal,
        number=1,
        status="accepted",
        total=1000,
        sent_at=timezone.now(),
        created_by=user,
    )
    Ticket.objects.create(
        client=client,
        title="Broken",
        description="x",
        kind="bug",
        coverage="bug_window",
        reported_on=today() - timedelta(days=1),
    )
    return api


def get(api, name, query=""):
    response = api.get(f"{BASE}{name}/{query}")
    assert response.status_code == 200, (name, response.content)
    return response.json()


def test_every_report_runs_on_an_empty_database():
    _, api = make()
    for name in REPORTS:
        get(api, name)
    assert api.get(BASE).json()["reports"] == list(REPORTS)


def test_sales_reports(world):
    assert get(world, "pipeline")["rows"] == [
        {
            "currency": "PKR",
            "deals": 1,
            "value": "500.00",
            "weighted": "200.00",
            "stage": "Proposal",
        }
    ]
    assert get(world, "forecast")["rows"][0]["month"] == today().strftime("%Y-%m")
    assert get(world, "win-rate")["win_rate_percent"] == 100.0
    assert get(world, "sales-cycle")["won_deals"] == 1
    assert [row["title"] for row in get(world, "stalled-deals")["rows"]] == ["Open"]
    assert get(world, "stalled-deals", "?days=60")["count"] == 0
    funnel = get(world, "lead-funnel")
    assert (funnel["total"], funnel["won"]) == (1, 1)
    assert get(world, "outreach")["rows"][0]["reply_percent"] == 100.0
    assert get(world, "proposals")["accepted_value"] == [{"currency": "PKR", "value": "1000.00"}]


def test_delivery_support_and_finance_reports(world):
    assert get(world, "delivery")["rows"][0]["overdue_tasks"] == 1
    assert get(world, "workload")["rows"][0]["logged_minutes"] == 90
    assert get(world, "support")["unanswered"] == 1
    owed = get(world, "receivables")["currencies"][0]
    assert (owed["outstanding"], owed["days_31_60"], owed["not_due"]) == (
        "500.00",
        "500.00",
        "0.00",
    )
    month = get(world, "revenue")["rows"][0]
    assert (month["collected"], month["expenses"], month["net_cash"]) == (
        "300.00",
        "100.00",
        "200.00",
    )
    project = get(world, "profitability")["rows"][0]
    assert (project["margin"], project["logged_hours"]) == ("700.00", 1.5)
    assert Decimal(project["invoiced"]) == 800


def test_finance_reports_need_their_own_permission():
    _, api = make(codes=("analytics.view",))
    assert api.get(f"{BASE}pipeline/").status_code == 200
    assert api.get(f"{BASE}revenue/").status_code == 403
    assert "revenue" not in api.get(BASE).json()["reports"]
    _, nobody = make("n@example.com", codes=())
    assert nobody.get(f"{BASE}pipeline/").status_code == 403
    assert APIClient().get(BASE).status_code == 403


def test_bad_input():
    _, api = make()
    assert api.get(f"{BASE}nothing/").status_code == 404
    assert api.get(f"{BASE}win-rate/?start=2026-02-01&end=2026-01-01").status_code == 400
    assert api.get(f"{BASE}stalled-deals/?days=0").status_code == 400
