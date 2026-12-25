from datetime import timedelta
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.crm.models import Deal, PipelineStage
from apps.leads.models import Business, Lead, LeadSource
from apps.proposals import services
from apps.proposals.models import ProposalVersion
from apps.service_catalog.models import Service, ServicePriceRule

pytestmark = pytest.mark.django_db
ALL = (
    "crm.view",
    "proposals.view",
    "proposals.manage",
    "proposals.approve",
    "proposals.discount",
)


def make(email="a@example.com", codes=ALL):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def make_deal(user):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha <Traders>", source=source)
    lead = Lead.objects.create(business=business, owner=user, status="qualified")
    stage = PipelineStage.objects.get(name="Proposal")
    return Deal.objects.create(title="Web", lead=lead, owner=user, stage=stage)


def priced_service():
    service = Service.objects.first()
    service.pricing_model = "range"
    service.save()
    ServicePriceRule.objects.create(
        service=service, min_amount=50000, max_amount=90000, tax_rate=10
    )
    return service


def create(client, deal, price="60000.00", **version):
    line = {"description": "Website & <setup>", "quantity": "2", "unit_price": price}
    line["service"] = str(priced_service().pk)
    body = {
        "scope": "Five pages",
        "valid_until": str(services.today() + timedelta(days=14)),
        "payment_schedule": [{"label": "Advance", "percent": 100}],
        "lines": [line],
        **version,
    }
    data = {"deal": str(deal.pk), "title": "Website", "version": body}
    return client.post("/api/v1/proposals/", data, format="json")


def url(version_id, action=""):
    return f"/api/v1/proposal-versions/{version_id}/{action}"


def outcome(client, version_id, name):
    return client.post(url(version_id, "outcome/"), {"outcome": name}, format="json")


def test_totals_discount_and_number():
    user, client = make()
    response = create(client, make_deal(user), discount="20000.00")
    assert response.status_code == 201, response.json()
    latest = response.json()["latest"]
    assert response.json()["number"].endswith("-0001")
    assert (latest["subtotal"], latest["tax_total"], latest["total"]) == (
        "120000.00",
        "10000.00",
        "110000.00",
    )


@pytest.mark.parametrize("extra", [{"discount": "1.00"}, {"price": "100.00"}])
def test_discounts_need_the_discount_permission(extra):
    user, client = make(codes=[c for c in ALL if c != "proposals.discount"])
    version = create(client, make_deal(user), **extra).json()["latest"]
    assert client.post(url(version["id"], "approve/")).status_code == 403


def test_full_flow_updates_the_deal_and_locks_the_version():
    user, client = make()
    deal = make_deal(user)
    version = create(client, deal).json()["latest"]["id"]
    assert outcome(client, version, "sent").status_code == 400
    assert client.post(url(version, "approve/")).status_code == 200
    assert client.patch(url(version), {"scope": "x"}, format="json").status_code == 400
    assert outcome(client, version, "sent").status_code == 200
    assert outcome(client, version, "accepted").status_code == 200
    assert outcome(client, version, "accepted").status_code == 200
    deal.refresh_from_db()
    assert deal.expected_value == Decimal("132000.00")
    assert deal.services.count() == 1 and deal.is_open


def test_new_version_supersedes_and_keeps_history():
    user, client = make()
    proposal = create(client, make_deal(user)).json()
    first = proposal["latest"]["id"]
    client.post(url(first, "approve/"))
    versions = f"/api/v1/proposals/{proposal['id']}/versions/"
    response = client.post(versions, {"scope": "Six pages"}, format="json")
    assert response.status_code == 201, response.json()
    assert response.json()["total"] == "132000.00"
    assert ProposalVersion.objects.get(pk=first).status == "superseded"
    assert ProposalVersion.objects.get(pk=first).scope == "Five pages"
    assert outcome(client, first, "sent").status_code == 400
    assert len(client.get(versions).json()) == 2


def test_catalog_price_change_does_not_alter_old_versions():
    user, client = make()
    version = create(client, make_deal(user)).json()["latest"]["id"]
    ServicePriceRule.objects.update(min_amount=80000)
    data = client.get(url(version)).json()
    assert data["lines"][0]["price_snapshot"]["min"] == "50000.00"
    assert data["total"] == "132000.00"


def test_expiry():
    user, client = make()
    version = create(client, make_deal(user)).json()["latest"]["id"]
    client.post(url(version, "approve/"))
    outcome(client, version, "sent")
    ProposalVersion.objects.update(valid_until=services.today() - timedelta(days=1))
    assert outcome(client, version, "accepted").status_code == 400
    assert services.expire_old_versions() == 1


def test_pdf_and_privacy():
    user, client = make()
    version = create(client, make_deal(user)).json()["latest"]["id"]
    response = client.get(url(version, "pdf/"))
    assert response.status_code == 200 and response.content.startswith(b"%PDF")
    other_user, other = make("b@example.com")
    assert other.get(url(version, "pdf/")).status_code == 404
    assert other.post(url(version, "approve/")).status_code == 404
    assert other.get("/api/v1/proposals/").json()["count"] == 0
    assert create(other, Deal.objects.get()).status_code == 400
