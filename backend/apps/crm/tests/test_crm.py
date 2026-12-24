from concurrent.futures import ThreadPoolExecutor

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.clients.models import Client
from apps.crm.models import Deal, PipelineStage
from apps.leads.models import Business, Lead, LeadSource
from apps.service_catalog.models import Service

pytestmark = pytest.mark.django_db
DEALS = "/api/v1/crm/deals/"
ALL = ("crm.view", "crm.view_all", "crm.manage", "leads.view", "leads.view_all", "clients.view")
REP = ("crm.view", "crm.manage", "leads.view", "clients.view")


def make(email, codes=ALL):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def lead_for(owner, name="Alpha", status="qualified"):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name=name, source=source)
    return Lead.objects.create(business=business, owner=owner, status=status)


def open_deal(client, lead, **extra):
    service = Service.objects.first()
    data = {"title": "Website", "lead": str(lead.pk), "services": [str(service.pk)]}
    return client.post(DEALS, {**data, "expected_value": "50000.00", **extra}, format="json")


def move(client, deal_id, name, **extra):
    stage = PipelineStage.objects.get(name=name)
    url = f"{DEALS}{deal_id}/stage/"
    return client.post(url, {"stage": str(stage.pk), **extra}, format="json")


def test_only_qualified_leads_and_only_one_open_deal():
    user, client = make("a@example.com")
    assert open_deal(client, lead_for(user, status="new")).status_code == 400
    lead = lead_for(user, "Beta")
    assert open_deal(client, lead).status_code == 201
    assert open_deal(client, lead).status_code == 400
    assert Deal.objects.count() == 1


def test_won_creates_one_client_and_is_final():
    user, client = make("a@example.com")
    lead = lead_for(user)
    deal_id = open_deal(client, lead).json()["id"]
    assert move(client, deal_id, "Won").status_code == 200
    assert move(client, deal_id, "Won").status_code == 200
    assert move(client, deal_id, "Proposal").status_code == 400
    second = open_deal(client, lead).json()
    assert second["client"] == str(Client.objects.get().pk)
    assert move(client, second["id"], "Won").status_code == 200
    assert Client.objects.count() == 1


@pytest.mark.parametrize("missing", [{"expected_value": "0"}, {"services": []}])
def test_incomplete_deal_cannot_be_won(missing):
    user, client = make("a@example.com")
    deal_id = open_deal(client, lead_for(user), **missing).json()["id"]
    assert move(client, deal_id, "Won").status_code == 400
    assert not Client.objects.exists()
    assert Deal.objects.get().stage.name == "New"


def test_lost_needs_reason_and_can_reopen():
    user, client = make("a@example.com")
    deal_id = open_deal(client, lead_for(user)).json()["id"]
    assert move(client, deal_id, "Lost").status_code == 400
    assert move(client, deal_id, "Lost", lost_reason="Budget").status_code == 200
    assert client.patch(f"{DEALS}{deal_id}/", {"title": "x"}, format="json").status_code == 400
    assert move(client, deal_id, "Meeting").status_code == 200
    assert Deal.objects.get().lost_reason == ""


def test_users_cannot_reach_other_peoples_records():
    owner, boss = make("boss@example.com")
    lead = lead_for(owner)
    deal_id = open_deal(boss, lead).json()["id"]
    _, rep = make("rep@example.com", REP)
    assert rep.get(DEALS).json()["count"] == 0
    assert rep.get(f"{DEALS}{deal_id}/").status_code == 404
    assert move(rep, deal_id, "Won").status_code == 404
    assert open_deal(rep, lead).status_code == 400
    note = {"deal": deal_id, "kind": "note", "summary": "x"}
    assert rep.post("/api/v1/crm/activities/", note, format="json").status_code == 400
    contact = {"business": str(lead.business_id), "name": "A", "source": "manual"}
    assert rep.post("/api/v1/crm/contacts/", contact, format="json").status_code == 400
    assert rep.get("/api/v1/crm/summary/").json()["stages"] == []


def test_contacts_timeline_and_summary():
    user, client = make("a@example.com")
    lead = lead_for(user)
    contact = {
        "business": str(lead.business_id),
        "name": "Ali",
        "email": "Ali@Alpha.pk",
        "source": "website",
    }
    url = "/api/v1/crm/contacts/"
    assert client.post(url, contact, format="json").status_code == 201
    assert client.post(url, contact, format="json").status_code == 400
    deal_id = open_deal(client, lead).json()["id"]
    note = {"deal": deal_id, "kind": "call", "summary": "Spoke to Ali"}
    assert client.post("/api/v1/crm/activities/", note, format="json").status_code == 201
    move(client, deal_id, "Won")
    timeline = client.get(f"/api/v1/crm/activities/?deal={deal_id}").json()
    assert timeline["count"] == 2
    data = client.get("/api/v1/crm/summary/").json()
    assert data["win_rate"] == 1.0
    assert data["stages"][0]["value"] == "50000.00"
    assert client.get("/api/v1/clients/").json()["count"] == 1
    assert client.get(f"{DEALS}?stage=bad").status_code == 400


def test_anonymous_and_unpermitted_are_denied():
    assert APIClient().get(DEALS).status_code == 403
    _, client = make("none@example.com", ())
    assert client.get(DEALS).status_code == 403
    assert client.post("/api/v1/crm/stages/", {"name": "x"}).status_code == 403


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_requests_make_one_deal():
    user, _ = make("a@example.com")
    lead = lead_for(user)

    def attempt(_):
        client = APIClient()
        client.force_authenticate(user)
        try:
            return open_deal(client, lead).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(attempt, range(4)))
    assert sorted(codes) == [201, 400, 400, 400]
    assert Deal.objects.count() == 1
