from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from django.db import connection
from rest_framework.test import APIClient

from apps.accounts.models import Permission, Role, User
from apps.clients.models import Client
from apps.finance.models import Invoice, Payment
from apps.leads.models import Business, LeadSource
from apps.proposals.services import today

pytestmark = pytest.mark.django_db
BASE = "/api/v1/finance/"


def make(email="f@example.com", codes=("finance.view", "finance.manage")):
    user = User.objects.create_user(email, "a-Strong-pass-123")
    role = Role.objects.create(name=email)
    role.permissions.set(Permission.objects.filter(codename__in=codes))
    user.roles.add(role)
    api = APIClient()
    api.force_authenticate(user)
    return user, api


def draft(user, api, **extra):
    source = LeadSource.objects.get(name="Manual entry")
    business = Business.objects.create(name="Alpha", source=source)
    client = Client.objects.create(business=business, name="Alpha", account_owner=user)
    line = {"description": "Work", "quantity": "3", "unit_price": "33.33", "tax_rate": "17"}
    data = {"client": str(client.pk), "due_date": str(today() + timedelta(days=7))}
    return api.post(f"{BASE}invoices/", {**data, "lines": [line], **extra}, format="json")


def issued(user, api):
    pk = draft(user, api).json()["id"]
    assert api.post(f"{BASE}invoices/{pk}/issue/").status_code == 200
    return pk


def pay(api, invoice, amount, key):
    data = {"amount": amount, "paid_on": str(today()), "method": "bank", "idempotency_key": key}
    return api.post(f"{BASE}invoices/{invoice}/payments/", data, format="json")


def test_totals_and_numbers_are_assigned_at_issue():
    user, api = make()
    body = draft(user, api).json()
    assert (body["subtotal"], body["tax_total"], body["total"]) == ("99.99", "17.00", "116.99")
    assert body["number"] is None
    url = f"{BASE}invoices/{body['id']}/"
    first = api.post(f"{url}issue/").json()["number"]
    assert first.endswith("-0001") and api.post(f"{url}issue/").json()["number"] == first
    assert api.patch(url, {"notes": "x"}, format="json").status_code == 400
    assert api.get(f"{url}pdf/").content.startswith(b"%PDF")


def test_payments_are_counted_once_and_can_be_reversed():
    user, api = make()
    invoice = issued(user, api)
    assert pay(api, invoice, "16.99", "a").status_code == 201
    assert pay(api, invoice, "16.99", "a").status_code == 200
    assert pay(api, invoice, "20.00", "a").status_code == 400
    assert pay(api, invoice, "100.01", "b").status_code == 400
    assert pay(api, invoice, "100.00", "b").status_code == 201
    assert Invoice.objects.get().status == "paid"
    void = f"{BASE}invoices/{invoice}/void/"
    assert api.post(void, {"reason": "x"}, format="json").status_code == 400
    for payment in Payment.objects.all():
        url = f"{BASE}payments/{payment.pk}/reverse/"
        assert api.post(url, {"reason": "bounced"}, format="json").status_code == 200
    assert Invoice.objects.get().status == "issued"
    assert api.post(void, {"reason": "x"}, format="json").status_code == 200


def test_summary_margin_and_overdue():
    user, api = make()
    invoice = issued(user, api)
    pay(api, invoice, "16.99", "a")
    expense = {
        "category": "hosting",
        "description": "x",
        "amount": "40.00",
        "spent_on": str(today()),
    }
    assert api.post(f"{BASE}expenses/", expense, format="json").status_code == 201
    Invoice.objects.update(due_date=today() - timedelta(days=1))
    row = api.get(f"{BASE}summary/").json()["currencies"][0]
    assert (row["outstanding"], row["overdue"], row["margin"]) == ("100.00", "100.00", "59.99")
    assert api.get(f"{BASE}invoices/?overdue=true").json()["count"] == 1


def test_needs_permission():
    _, api = make(codes=())
    assert api.get(f"{BASE}invoices/").status_code == 403
    assert api.get(f"{BASE}summary/").status_code == 403


@pytest.mark.django_db(transaction=True, serialized_rollback=True)
def test_simultaneous_payments_cannot_overpay():
    user, api = make()
    invoice = issued(user, api)

    def attempt(key):
        other = APIClient()
        other.force_authenticate(user)
        try:
            return pay(other, invoice, "116.99", str(key)).status_code
        finally:
            connection.close()

    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(attempt, range(4)))
    assert sorted(codes) == [201, 400, 400, 400]
    assert Payment.objects.count() == 1
