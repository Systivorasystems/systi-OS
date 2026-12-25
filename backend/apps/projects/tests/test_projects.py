from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.clients.models import Client, OnboardingItem
from apps.crm.models import Deal, PipelineStage
from apps.leads.models import Business, Lead, LeadSource
from apps.projects.models import Project, SupportWindow
from apps.service_catalog.models import DeliveryTemplate, Service

pytestmark = pytest.mark.django_db
PM = (
    "projects.view",
    "projects.manage",
    "tasks.work",
    "clients.view",
    "clients.manage",
    "crm.view",
)
DEV = ("projects.view", "tasks.work")


def make(email="pm@example.com", codes=PM):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def won_deal(user, stage="Won"):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha", source=source)
    lead = Lead.objects.create(business=business, owner=user, status="qualified")
    service = Service.objects.first()
    service.delivery_template = DeliveryTemplate.objects.create(
        name="Web test", milestones=["Design", "Launch"], checklist=["Wireframes"]
    )
    service.save()
    client = Client.objects.create(business=business, name="Alpha", account_owner=user)
    deal = Deal.objects.create(
        title="Website",
        lead=lead,
        owner=user,
        client=client,
        expected_value=1000,
        stage=PipelineStage.objects.get(name=stage),
        is_open=stage != "Won",
    )
    deal.services.add(service)
    return deal


def start(client, deal, **extra):
    return client.post("/api/v1/projects/", {"deal": str(deal.pk), **extra}, format="json")


def add_task(client, project, **extra):
    url = f"/api/v1/projects/{project}/tasks/"
    return client.post(url, {"title": "Build", **extra}, format="json")


def patch(client, task, **data):
    return client.patch(f"/api/v1/tasks/{task}/", data, format="json")


def test_template_builds_project_once():
    user, client = make()
    deal = won_deal(user)
    first = start(client, deal)
    assert first.status_code == 201, first.json()
    again = start(client, deal)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    project = Project.objects.get()
    assert [m.title for m in project.milestones.all()] == ["Design", "Launch"]
    assert project.tasks.get().title == "Wireframes"
    assert project.budget_amount == 1000
    assert OnboardingItem.objects.count() == 5


def test_only_won_deals():
    user, client = make()
    assert start(client, won_deal(user, "Meeting")).status_code == 400


def test_dependencies():
    user, client = make()
    project = start(client, won_deal(user)).json()["id"]
    first = add_task(client, project).json()["id"]
    second = add_task(client, project, depends_on=[first]).json()["id"]
    assert patch(client, second, status="in_progress").status_code == 400
    assert patch(client, first, depends_on=[second]).status_code == 400
    assert patch(client, first, status="done").status_code == 200
    assert patch(client, second, status="in_progress").status_code == 200
    assert patch(client, first, status="todo").status_code == 400
    assert patch(client, second, status="blocked").status_code == 400


def test_developer_limits():
    pm, client = make()
    dev, worker = make("dev@example.com", DEV)
    project = start(client, won_deal(pm)).json()["id"]
    assert worker.get(f"/api/v1/projects/{project}/").status_code == 404
    mine = add_task(client, project, assignee=str(dev.pk)).json()["id"]
    other = add_task(client, project).json()["id"]
    seen = worker.get(f"/api/v1/projects/{project}/").json()
    assert "budget_amount" not in seen
    assert patch(worker, mine, status="in_progress").status_code == 200
    assert patch(worker, mine, title="x").status_code == 403
    assert patch(worker, other, status="done").status_code == 403
    assert add_task(worker, project).status_code == 403
    logs = f"/api/v1/tasks/{mine}/work-logs/"
    assert worker.post(logs, {"minutes": 90}, format="json").status_code == 201


def test_completion_opens_30_day_window():
    user, client = make()
    project = start(client, won_deal(user)).json()["id"]
    complete = f"/api/v1/projects/{project}/complete/"
    assert client.post(complete).status_code == 400
    data = {"project": project, "title": "Site", "url": "https://example.com/v1"}
    old = client.post("/api/v1/deliverables/", data, format="json").json()["id"]
    review = {"approved": False, "feedback": "Fix header"}
    client.post(f"/api/v1/deliverables/{old}/review/", review, format="json")
    new = client.post("/api/v1/deliverables/", data, format="json").json()["id"]
    client.post(f"/api/v1/deliverables/{new}/review/", {"approved": True}, format="json")
    for task in Project.objects.get().tasks.all():
        assert patch(client, task.pk, status="done").status_code == 200
    for milestone in Project.objects.get().milestones.all():
        response = client.post(f"/api/v1/milestones/{milestone.pk}/approve/")
        assert response.status_code == 200
    response = client.post(complete)
    assert response.status_code == 200, response.json()
    assert client.post(complete).status_code == 200
    window = SupportWindow.objects.get()
    assert window.ends_on - window.starts_on == timedelta(days=30)
    assert add_task(client, project).status_code == 400


def test_change_request_updates_budget_once():
    user, client = make()
    project = start(client, won_deal(user)).json()["id"]
    data = {"project": project, "title": "Blog", "description": "x", "extra_cost": "250.00"}
    change = client.post("/api/v1/change-requests/", data, format="json").json()["id"]
    decide = f"/api/v1/change-requests/{change}/decide/"
    assert client.post(decide, {"approved": True}, format="json").status_code == 200
    assert client.post(decide, {"approved": True}, format="json").status_code == 400
    assert Project.objects.get().budget_amount == Decimal("1250.00")
    assert client.get(f"/api/v1/projects/{project}/health/").json()["approved_changes"] == 1


def test_creator_can_hand_the_project_to_another_manager():
    user, client = make()
    other, _ = make("other@example.com")
    assert start(client, won_deal(user), manager=str(other.pk)).status_code == 201


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_requests_make_one_project():
    user, _ = make()
    deal = won_deal(user)

    def attempt(_):
        client = APIClient()
        client.force_authenticate(user)
        try:
            return start(client, deal).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(attempt, range(4)))
    assert sorted(codes) == [200, 200, 200, 201]
    assert Project.objects.count() == 1
