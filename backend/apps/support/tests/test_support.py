from datetime import timedelta

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.clients.models import Client
from apps.crm.models import Deal, PipelineStage
from apps.leads.models import Business, Lead, LeadSource
from apps.projects.models import Project, SupportWindow
from apps.proposals.services import today

pytestmark = pytest.mark.django_db
TICKETS = "/api/v1/support/tickets/"


def make(email="s@example.com", codes=("support.view", "support.manage")):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    api = APIClient()
    api.force_authenticate(user)
    return user, api


def delivered(user, days_ago):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha", source=source)
    client = Client.objects.create(business=business, name="Alpha", account_owner=user)
    lead = Lead.objects.create(business=business, owner=user, status="qualified")
    stage = PipelineStage.objects.get(name="Won")
    deal = Deal.objects.create(
        title="Web", lead=lead, owner=user, client=client, stage=stage, is_open=False
    )
    start = today() - timedelta(days=days_ago)
    project = Project.objects.create(
        client=client, deal=deal, name="Web", manager=user, start_date=start
    )
    SupportWindow.objects.create(
        project=project,
        starts_on=start,
        ends_on=start + timedelta(days=30),
        scope="Bugs",
        approved_by=user,
    )
    return client, project


def ticket(api, client, project, kind="bug", **extra):
    data = {
        "client": str(client.pk),
        "project": str(project.pk),
        "title": "Broken",
        "description": "x",
        "kind": kind,
        **extra,
    }
    return api.post(TICKETS, data, format="json")


@pytest.mark.parametrize("days,coverage", [(30, "bug_window"), (31, "out_of_scope")])
def test_bug_window_boundary(days, coverage):
    user, api = make()
    response = ticket(api, *delivered(user, days))
    assert response.status_code == 201, response.json()
    assert response.json()["coverage"] == coverage


def test_features_are_not_bug_fixes_and_override_needs_reason():
    user, api = make()
    client, project = delivered(user, 1)
    body = ticket(api, client, project, "feature").json()
    assert body["coverage"] == "out_of_scope"
    url = f"{TICKETS}{body['id']}/"
    assert api.patch(url, {"kind": "bug"}, format="json").json()["coverage"] == "bug_window"
    change = {"coverage": "out_of_scope"}
    assert api.patch(url, change, format="json").status_code == 400
    change["coverage_reason"] = "Third-party plugin"
    assert api.patch(url, change, format="json").status_code == 200
    kept = api.patch(url, {"kind": "question"}, format="json").json()
    assert kept["coverage"] == "out_of_scope"


def test_maintenance_plan_and_renewals():
    user, api = make()
    client, project = delivered(user, 90)
    plans = "/api/v1/support/maintenance-plans/"
    plan = {
        "client": str(client.pk),
        "name": "Care",
        "scope": "Updates",
        "starts_on": str(today()),
        "renews_on": str(today() + timedelta(days=20)),
    }
    created = api.post(plans, plan, format="json")
    assert created.status_code == 201, created.json()
    assert ticket(api, client, project).json()["coverage"] == "maintenance"
    assert api.get(f"{plans}?renewing_within=30").json()["count"] == 1
    assert api.get(f"{plans}?renewing_within=5").json()["count"] == 0


def test_response_and_resolution():
    user, api = make()
    url = f"{TICKETS}{ticket(api, *delivered(user, 1)).json()['id']}/"
    api.post(f"{url}comments/", {"body": "internal"}, format="json")
    assert api.get(url).json()["first_response_at"] is None
    reply = {"body": "Looking", "is_internal": False}
    api.post(f"{url}comments/", reply, format="json")
    assert api.get(url).json()["first_response_at"]
    assert api.patch(url, {"status": "resolved"}, format="json").status_code == 400
    done = {"status": "resolved", "resolution": "Fixed"}
    assert api.patch(url, done, format="json").json()["resolved_at"]


def test_others_cannot_see_or_open_tickets():
    user, api = make()
    client, project = delivered(user, 1)
    pk = ticket(api, client, project).json()["id"]
    _, other = make("o@example.com")
    assert other.get(f"{TICKETS}{pk}/").status_code == 404
    assert ticket(other, client, project).status_code == 400
