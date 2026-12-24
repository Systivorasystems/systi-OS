import re

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.audit.models import AuditLog

pytestmark = pytest.mark.django_db
PASSWORD = "a-Strong-pass-123"
USERS = "/api/v1/admin/users/"


def make_user(email, *codes):
    user = User.objects.create_user(email, PASSWORD)
    if codes:
        role = Role.objects.create(name=f"role-{email}")
        role.permissions.set(Permission.objects.filter(codename__in=codes))
        user.roles.add(role)
    return user


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


def login(client, password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"email": "a@example.com", "password": password})


def test_login_me_logout_are_audited():
    make_user("a@example.com")
    client = APIClient()
    assert login(client).status_code == 200
    assert client.get("/api/v1/auth/me/").json()["email"] == "a@example.com"
    assert client.post("/api/v1/auth/logout/").status_code == 204
    assert client.get("/api/v1/auth/me/").status_code == 403
    assert set(AuditLog.objects.values_list("action", flat=True)) == {"auth.login", "auth.logout"}


def test_login_requires_csrf_token():
    make_user("a@example.com")
    client = APIClient(enforce_csrf_checks=True)
    assert login(client).status_code == 403


def test_bad_login_is_audited_and_throttled():
    make_user("a@example.com")
    client = APIClient()
    for _ in range(5):
        assert login(client, "wrong").status_code == 403
    response = login(client, "wrong")
    assert response.status_code == 429
    assert response.json()["code"] == "throttled"
    assert AuditLog.objects.filter(action="auth.login_failed").count() == 5


def test_password_reset_works_once():
    make_user("a@example.com")
    client = APIClient()
    url = "/api/v1/auth/password-reset/"
    assert client.post(url, {"email": "nobody@example.com"}).status_code == 204
    assert not mail.outbox
    assert client.post(url, {"email": "a@example.com"}).status_code == 204
    uid, token = re.search(r"uid=(.+)&token=(\S+)", mail.outbox[0].body).groups()
    data = {"uid": uid, "token": token, "password": "another-Strong-pass-456"}
    assert client.post(url + "confirm/", data).status_code == 204
    assert client.post(url + "confirm/", data).status_code == 400
    assert login(client, "another-Strong-pass-456").status_code == 200


def test_seven_roles_seeded_without_permissions():
    roles = Role.objects.filter(is_system_role=True)
    assert roles.count() == 7
    assert not roles.filter(permissions__isnull=False).exists()


@pytest.mark.parametrize("url", [USERS, "/api/v1/admin/roles/", "/api/v1/admin/audit-logs/"])
def test_admin_endpoints_need_permission(url):
    assert APIClient().get(url).status_code == 403
    assert client_for(make_user("a@example.com")).get(url).status_code == 403


def test_view_permission_does_not_allow_changes():
    viewer = client_for(make_user("v@example.com", "accounts.view_users"))
    assert viewer.get(USERS).status_code == 200
    assert viewer.post(USERS, {"email": "x@example.com"}).status_code == 403


def test_manager_cannot_touch_superuser_or_escalate():
    boss = User.objects.create_superuser("boss@example.com", PASSWORD)
    manager = make_user("m@example.com", "accounts.manage_users", "accounts.manage_roles")
    target = make_user("t@example.com")
    audit_role = Role.objects.create(name="auditors")
    audit_role.permissions.set(Permission.objects.filter(codename="audit.view_logs"))
    client = client_for(manager)

    assert client.patch(f"{USERS}{boss.pk}/", {"is_active": False}).status_code == 403
    for user in (target, manager):
        response = client.patch(f"{USERS}{user.pk}/", {"roles": [audit_role.pk]}, format="json")
        assert response.status_code == 403
        assert not user.roles.filter(pk=audit_role.pk).exists()


def test_superuser_creates_user_with_role_and_it_is_audited():
    boss = client_for(User.objects.create_superuser("boss@example.com", PASSWORD))
    role = Role.objects.get(name="Sales")
    data = {"email": "New@Example.com", "password": PASSWORD, "roles": [str(role.pk)]}
    response = boss.post(USERS, data, format="json")
    assert response.status_code == 201
    assert response.json()["email"] == "new@example.com"
    assert "password" not in response.json()
    assert AuditLog.objects.get(action="user.created").after["roles"] == ["Sales"]
    assert boss.post(USERS, data, format="json").json()["code"] == "validation_error"
