import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User

pytestmark = pytest.mark.django_db
URL = "/api/v1/knowledge/articles/"
ALL = ("knowledge.view", "knowledge.manage", "knowledge.approve")


def make(email="k@example.com", codes=ALL):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    api = APIClient()
    api.force_authenticate(user)
    return api


def article(api, title="Refund policy", body="Refunds are reviewed within seven days."):
    response = api.post(URL, {"title": title, "body": body}, format="json")
    assert response.status_code == 201, response.data
    return response.data


def test_viewers_see_only_approved_articles():
    writer, viewer = make(), make("v@example.com", ("knowledge.view",))
    item = article(writer)
    assert viewer.get(URL).data["count"] == 0
    writer.post(f"{URL}{item['id']}/approve/", {"version": 1}, format="json")
    assert viewer.get(URL).data["count"] == 1
    assert viewer.post(URL, {"title": "x", "body": "y"}, format="json").status_code == 403


def test_edit_removes_approval_and_old_version_cannot_be_approved():
    api = make()
    item = article(api)
    url = f"{URL}{item['id']}/"
    api.post(f"{url}approve/", {"version": 1}, format="json")
    edited = api.patch(url, {"body": "New text"}, format="json").data
    assert (edited["status"], edited["version"]) == ("draft", 2)
    assert api.post(f"{url}approve/", {"version": 1}, format="json").status_code == 400


def test_approval_needs_its_own_permission():
    api = make(codes=("knowledge.view", "knowledge.manage"))
    item = article(api)
    response = api.post(f"{URL}{item['id']}/approve/", {"version": 1}, format="json")
    assert response.status_code == 403


def test_search_and_archive():
    api = make()
    item = article(api)
    article(api, "Office hours", "We open at nine.")
    assert api.get(URL, {"search": "refund"}).data["count"] == 1
    assert api.post(f"{URL}{item['id']}/archive/").data["status"] == "archived"
