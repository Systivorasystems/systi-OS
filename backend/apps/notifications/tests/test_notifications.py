from datetime import timedelta

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.analytics.tests.test_analytics import world  # noqa: F401
from apps.notifications import reminders, services, tasks
from apps.notifications.models import Notification, NotificationPreference
from apps.projects.models import SupportWindow
from apps.proposals.services import today

pytestmark = pytest.mark.django_db


def test_reminders_are_made_once(world):  # noqa: F811
    user = User.objects.get()
    project = user.managed_projects.get()
    SupportWindow.objects.create(
        project=project,
        starts_on=today() - timedelta(days=25),
        ends_on=today() + timedelta(days=5),
        scope="bugs",
        approved_by=user,
    )
    role = Role.objects.create(name="ops")
    role.permissions.set(Permission.objects.filter(codename__in=("finance.view", "support.manage")))
    user.roles.add(role)
    assert tasks.daily_reminders() == 4
    assert tasks.daily_reminders() == 0
    assert set(Notification.objects.values_list("kind", flat=True)) == {
        "task_overdue",
        "invoice_overdue",
        "support_window",
        "ticket_unanswered",
    }


def test_briefing_hides_money_without_finance_permission(world):  # noqa: F811
    other = User.objects.create_user("s@example.com", "a-Strong-pass-123")
    role = Role.objects.create(name="sales only")
    role.permissions.set(Permission.objects.filter(codename="analytics.view"))
    other.roles.add(role)
    User.objects.create_user("none@example.com", "a-Strong-pass-123")
    assert reminders.weekly_briefing() == 2
    assert reminders.weekly_briefing() == 0
    assert "invoices" not in Notification.objects.get(user=other).body
    full = Notification.objects.exclude(user=other).get().body
    assert "Outstanding invoices (PKR): 500.00" in full


def user_with_client():
    user = User.objects.create_user("u@example.com", "a-Strong-pass-123")
    api = APIClient()
    api.force_authenticate(user)
    return user, api


def note(user, key="k"):
    return services.notify(user=user, kind="task_overdue", key=key, title="Hello")


def test_email_is_off_until_chosen():
    user, api = user_with_client()
    note(user)
    assert services.send_pending_emails() == 0 and not mail.outbox
    body = {"kind": "task_overdue", "email": True}
    assert api.patch("/api/v1/notification-preferences/", body, format="json").status_code == 200
    note(user, "second")
    assert services.send_pending_emails() == 1
    assert services.send_pending_emails() == 0
    assert [message.to for message in mail.outbox] == [["u@example.com"]]


def test_failed_email_is_retried_then_given_up(monkeypatch):
    user, _ = user_with_client()
    NotificationPreference.objects.create(user=user, kind="task_overdue", email=True)
    note(user)

    def fail(*args, **kwargs):
        raise OSError("down")

    monkeypatch.setattr(services, "send_mail", fail)
    for _ in range(services.MAX_ATTEMPTS):
        assert services.send_pending_emails() == 0
    item = Notification.objects.get()
    assert (item.email_status, item.email_attempts) == ("failed", services.MAX_ATTEMPTS)


def test_turned_off_means_nothing_is_made():
    user, _ = user_with_client()
    NotificationPreference.objects.create(user=user, kind="task_overdue", in_app=False)
    assert note(user) is False and not Notification.objects.exists()


def test_users_only_see_their_own():
    user, api = user_with_client()
    other = User.objects.create_user("o@example.com", "a-Strong-pass-123")
    note(user)
    note(other)
    base = "/api/v1/notifications/"
    assert api.get(base).json()["count"] == 1
    theirs = Notification.objects.get(user=other)
    assert api.post(f"{base}{theirs.pk}/read/").status_code == 404
    assert api.get(f"{base}unread-count/").json()["count"] == 1
    assert api.post(f"{base}read-all/").json()["count"] == 1
    assert api.get(f"{base}?unread=true").json()["count"] == 0
    theirs.refresh_from_db()
    assert theirs.read_at is None
