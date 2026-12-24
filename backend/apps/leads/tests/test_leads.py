from unittest.mock import patch

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.audit.models import AuditLog
from apps.leads.models import Business, Lead, LeadSource
from apps.prospecting.tasks import run_import

pytestmark = pytest.mark.django_db
LEADS = "/api/v1/leads/"
RUNS = "/api/v1/prospecting/search-runs/"
ALL = ("leads.view", "leads.view_all", "leads.manage", "leads.assign", "leads.import")


def make(email, *codes):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def new_lead(client, **extra):
    source = LeadSource.objects.get(name="Manual entry")
    data = {"name": "Alpha Traders (Pvt) Ltd", "city": "Karachi", "source": str(source.pk)}
    return client.post(LEADS, {**data, **extra}, format="json")


@pytest.mark.parametrize(
    "first,second",
    [
        ({"website_url": "https://www.alpha.pk/x"}, {"website_url": "http://alpha.pk"}),
        ({"phone": "0300-1234567"}, {"phone": "+92 300 1234567"}),
        ({"public_email": "Info@Alpha.pk"}, {"public_email": "info@alpha.pk"}),
    ],
)
def test_duplicates_are_rejected(first, second):
    _, client = make("a@example.com", *ALL)
    assert new_lead(client, **first).status_code == 201
    response = new_lead(client, name="Other name", **second)
    assert response.status_code == 400
    assert "duplicate_business" in response.json()["details"]
    assert Business.objects.count() == 1


def test_shared_social_domain_is_not_a_duplicate():
    _, client = make("a@example.com", *ALL)
    assert new_lead(client, website_url="https://facebook.com/a").status_code == 201
    response = new_lead(client, name="Beta Foods", website_url="https://facebook.com/b")
    assert response.status_code == 201


def test_users_only_see_and_change_their_own_leads():
    _, boss = make("boss@example.com", *ALL)
    rep, rep_client = make("rep@example.com", "leads.view", "leads.manage")
    lead = new_lead(boss).json()["id"]
    assert rep_client.get(LEADS).json()["count"] == 0
    assert rep_client.get(f"{LEADS}{lead}/").status_code == 404
    assert rep_client.patch(f"{LEADS}{lead}/", {"priority": "high"}).status_code == 404
    assert rep_client.post(f"{LEADS}{lead}/assign/", {"owner": rep.pk}).status_code == 403
    assert boss.post(f"{LEADS}{lead}/assign/", {"owner": rep.pk}).status_code == 200
    assert rep_client.get(LEADS).json()["count"] == 1
    assert AuditLog.objects.filter(action="lead.assigned").exists()


def test_status_rules_and_do_not_contact():
    _, boss = make("boss@example.com", *ALL)
    url = f"{LEADS}{new_lead(boss).json()['id']}/"
    assert boss.post(url + "status/", {"status": "rejected"}).status_code == 400
    response = boss.post(url + "status/", {"status": "rejected", "reason": "No budget"})
    assert response.status_code == 200
    assert boss.post(url + "status/", {"status": "qualified"}).status_code == 400
    assert boss.patch(url, {"do_not_contact": True}, format="json").status_code == 200


def test_evidence_is_append_only():
    _, boss = make("boss@example.com", *ALL)
    url = f"{LEADS}{new_lead(boss).json()['id']}/evidence/"
    data = {"evidence_type": "website", "claim": "No contact form"}
    assert boss.post(url, data).status_code == 201
    assert boss.post(url, {**data, "confidence": "2"}).status_code == 400
    assert boss.get(url).json()["count"] == 1
    assert boss.patch(url, data).status_code in (403, 405)


def test_csv_import_deduplicates_and_reports(django_capture_on_commit_callbacks):
    _, boss = make("boss@example.com", *ALL)
    source = LeadSource.objects.get(kind="csv")
    content = (
        "name,website_url,public_email,city\n"
        "Gamma Clinic,gamma.pk,,Karachi\n"
        "Gamma Again,https://www.gamma.pk,,Karachi\n"
        "Bad Row,,not-an-email,Karachi\n"
    )
    upload = SimpleUploadedFile("leads.csv", content.encode())
    with patch("apps.prospecting.api.run_import.delay", side_effect=run_import):
        with django_capture_on_commit_callbacks(execute=True):
            response = boss.post(
                RUNS, {"source": str(source.pk), "file": upload}, format="multipart"
            )
    assert response.status_code == 201, response.json()
    run = boss.get(f"{RUNS}{response.json()['id']}/").json()
    assert (run["created_count"], run["duplicate_count"], run["error_count"]) == (1, 1, 1)
    run_import(run["id"])
    assert Lead.objects.count() == 1


def test_no_access_without_permission():
    _, client = make("n@example.com")
    for url in (LEADS, RUNS, "/api/v1/lead-sources/"):
        assert client.get(url).status_code == 403
