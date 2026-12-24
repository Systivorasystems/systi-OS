import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.audit.models import AuditLog
from apps.service_catalog.models import Service

pytestmark = pytest.mark.django_db
SERVICES = "/api/v1/services/"
RULES = "/api/v1/price-rules/"


def client_with(*codes):
    user = User.objects.create_user("u@example.com", "a-Strong-pass-123")
    role = Role.objects.create(name="test-role")
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_ten_services_seeded_as_discovery_without_prices():
    assert Service.objects.filter(pricing_model="discovery").count() == 10
    assert not Service.objects.filter(price_rules__isnull=False).exists()


@pytest.mark.parametrize("path", ["services", "packages", "price-rules", "company"])
def test_catalog_needs_permission(path):
    assert APIClient().get(f"/api/v1/{path}/").status_code == 403
    assert client_with().get(f"/api/v1/{path}/").status_code == 403


def test_viewer_can_read_but_not_write():
    client = client_with("catalog.view")
    assert client.get(SERVICES).json()["count"] == 10
    assert client.post(SERVICES, {"name": "X"}).status_code == 403
    assert client.get("/api/v1/company/").json()["currency"] == "PKR"
    assert client.patch("/api/v1/company/", {"name": "X"}).status_code == 403


def test_create_is_audited_and_delete_is_not_allowed():
    client = client_with("catalog.view", "catalog.manage")
    response = client.post(SERVICES, {"name": "Cloud Setup"}, format="json")
    assert response.status_code == 201
    assert response.json()["slug"] == "cloud-setup"
    assert AuditLog.objects.filter(action="catalog.created").exists()
    assert client.delete(f"{SERVICES}{response.json()['id']}/").status_code in (403, 405)


def test_pricing_needs_permission():
    client = client_with("catalog.view", "catalog.manage")
    service = Service.objects.first()
    response = client.patch(f"{SERVICES}{service.pk}/", {"pricing_model": "range"})
    assert response.status_code == 403
    assert client.post(RULES, {"service": service.pk, "min_amount": "10"}).status_code == 403


def test_adding_prices_later():
    client = client_with("catalog.view", "catalog.manage", "catalog.manage_pricing")
    service = Service.objects.first()
    rule = {"service": str(service.pk), "min_amount": "1000.00", "max_amount": "2000.00"}
    assert client.post(RULES, rule, format="json").status_code == 400
    url = f"{SERVICES}{service.pk}/"
    assert client.patch(url, {"pricing_model": "range"}).status_code == 200
    assert client.post(RULES, {**rule, "max_amount": "500"}, format="json").status_code == 400
    response = client.post(RULES, rule, format="json")
    assert response.status_code == 201
    assert response.json()["requires_approval"] is True
    assert client.patch(url, {"pricing_model": "discovery"}).status_code == 400
