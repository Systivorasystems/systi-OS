import hashlib
import hmac
import json
from datetime import timedelta
from unittest.mock import patch

import pytest
from django.core import mail
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.leads.models import Business, Lead, LeadSource
from apps.outreach import services
from apps.outreach.models import Campaign, EmailTemplate, Message, Suppression

pytestmark = pytest.mark.django_db
BASE = "/api/v1/outreach/"
ALL = (
    "leads.view",
    "leads.view_all",
    "outreach.view",
    "outreach.view_all",
    "outreach.manage",
    "outreach.approve",
    "outreach.send",
)


@pytest.fixture(autouse=True)
def mail_and_queue(settings):
    settings.OUTREACH_TEST_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    settings.OUTREACH_LIVE = False
    with patch("apps.outreach.tasks.send_message.delay", side_effect=services.deliver):
        yield


def make(email="a@example.com", codes=ALL):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return user, client


def draft(user, client, **campaign_fields):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha", public_email="info@alpha.pk", source=source)
    lead = Lead.objects.create(business=business, owner=user, status="qualified")
    template = EmailTemplate.objects.create(
        name="t", subject="Hello {{ business_name }}", body="Hi {{ contact_name }}"
    )
    fields = {"send_start_hour": 0, "send_end_hour": 24, "weekdays_only": False}
    campaign = Campaign.objects.create(
        name="c", template=template, created_by=user, **{**fields, **campaign_fields}
    )
    response = client.post(
        f"{BASE}campaigns/{campaign.pk}/drafts/",
        {"recipients": [{"lead": str(lead.pk)}]},
        format="json",
    )
    assert response.status_code == 201, response.json()
    return lead, campaign, Message.objects.get()


def approve(client, message):
    url = f"{BASE}campaigns/{message.campaign_id}/approve/"
    return client.post(url, {"messages": [str(message.pk)]}, format="json")


def send(client, message, capture):
    with capture(execute=True):
        return client.post(f"{BASE}messages/{message.pk}/send/")


def test_nothing_is_sent_without_approval(django_capture_on_commit_callbacks):
    user, client = make()
    _, _, message = draft(user, client)
    assert send(client, message, django_capture_on_commit_callbacks).status_code == 400
    assert not mail.outbox


def test_approved_message_is_sent_once(django_capture_on_commit_callbacks):
    user, client = make()
    _, _, message = draft(user, client)
    assert approve(client, message).status_code == 200
    assert not mail.outbox
    send(client, message, django_capture_on_commit_callbacks)
    send(client, message, django_capture_on_commit_callbacks)
    services.deliver(message.pk)
    assert len(mail.outbox) == 1
    assert "/unsubscribe/" in mail.outbox[0].body


def test_editing_removes_approval(django_capture_on_commit_callbacks):
    user, client = make()
    _, _, message = draft(user, client)
    approve(client, message)
    url = f"{BASE}messages/{message.pk}/"
    assert client.patch(url, {"body": "New"}, format="json").status_code == 200
    assert send(client, message, django_capture_on_commit_callbacks).status_code == 400


def test_approve_and_send_need_their_own_permissions():
    user, client = make(codes=("leads.view", "outreach.view", "outreach.manage"))
    _, _, message = draft(user, client)
    assert approve(client, message).status_code == 403
    assert client.post(f"{BASE}messages/{message.pk}/send/").status_code == 403


def test_outside_sending_hours_waits(django_capture_on_commit_callbacks):
    user, client = make()
    _, _, message = draft(user, client)
    approve(client, message)
    later = timezone.now() + timedelta(hours=5)
    with patch("apps.outreach.services.next_send_time", return_value=later):
        send(client, message, django_capture_on_commit_callbacks)
    message.refresh_from_db()
    assert message.status == "approved" and message.scheduled_for == later
    assert not mail.outbox


def test_unsubscribe_needs_post_and_cancels_pending():
    user, client = make()
    _, _, message = draft(user, client)
    approve(client, message)
    url = services.unsubscribe_url(message).replace("http://localhost:8000", "")
    public = APIClient(enforce_csrf_checks=True)
    assert public.get(url).status_code == 200
    assert not Suppression.objects.exists()
    assert public.post(url).status_code == 200
    message.refresh_from_db()
    assert message.status == "cancelled"
    assert public.post(url[:-3] + "xx/").status_code == 404


def test_do_not_contact_is_checked_again_at_send(django_capture_on_commit_callbacks):
    user, client = make()
    lead, _, message = draft(user, client)
    approve(client, message)
    Lead.objects.filter(pk=lead.pk).update(do_not_contact=True)
    assert send(client, message, django_capture_on_commit_callbacks).status_code == 400
    assert not mail.outbox


@pytest.mark.parametrize("needs_approval,emails", [(True, 1), (False, 2)])
def test_follow_ups(django_capture_on_commit_callbacks, needs_approval, emails):
    user, client = make()
    follow = EmailTemplate.objects.create(name="f", subject="Again", body="Hi")
    _, _, message = draft(
        user,
        client,
        follow_up_template=follow,
        max_follow_ups=1,
        follow_ups_need_approval=needs_approval,
    )
    approve(client, message)
    send(client, message, django_capture_on_commit_callbacks)
    assert services.create_due_follow_ups() == 0
    Message.objects.update(sent_at=timezone.now() - timedelta(days=5))
    from apps.outreach.tasks import run_schedule

    run_schedule()
    run_schedule()
    assert Message.objects.count() == 2
    assert len(mail.outbox) == emails


def test_reply_stops_follow_ups(django_capture_on_commit_callbacks):
    user, client = make()
    follow = EmailTemplate.objects.create(name="f", subject="Again", body="Hi")
    _, _, message = draft(user, client, follow_up_template=follow, max_follow_ups=1)
    approve(client, message)
    send(client, message, django_capture_on_commit_callbacks)
    url = f"{BASE}messages/{message.pk}/outcome/"
    assert client.post(url, {"outcome": "replied"}, format="json").status_code == 200
    Message.objects.update(sent_at=timezone.now() - timedelta(days=5))
    assert services.create_due_follow_ups() == 0


def test_webhook_needs_signature_and_runs_once(settings, django_capture_on_commit_callbacks):
    settings.OUTREACH_WEBHOOK_SECRET = "s3cret"
    user, client = make()
    _, _, message = draft(user, client)
    approve(client, message)
    send(client, message, django_capture_on_commit_callbacks)
    message.refresh_from_db()
    body = json.dumps({"id": "e1", "type": "bounced", "message_id": message.provider_message_id})
    url = f"{BASE}webhooks/email/"
    public = APIClient()

    def post(signature):
        return public.post(url, body, content_type="application/json", HTTP_X_SIGNATURE=signature)

    assert post("wrong").status_code == 403
    good = hmac.new(b"s3cret", body.encode(), hashlib.sha256).hexdigest()
    assert post(good).status_code == 200
    assert post(good).status_code == 200
    assert Suppression.objects.get().reason == "bounce"


def test_suppressed_address_gets_no_draft():
    user, client = make()
    _, campaign, message = draft(user, client)
    for _ in range(2):
        response = client.post(f"{BASE}suppressions/", {"email": "INFO@alpha.pk"}, format="json")
        assert response.status_code == 201
    response = client.post(
        f"{BASE}campaigns/{campaign.pk}/drafts/",
        {"recipients": [{"lead": str(message.lead_id)}]},
        format="json",
    )
    assert response.json()["skipped"][0]["reason"] == "Address is suppressed."
