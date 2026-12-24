import uuid

import pytest
from django.db import IntegrityError

from apps.accounts.models import User

pytestmark = pytest.mark.django_db
PASSWORD = "a-Strong-pass-123"


def test_create_user_normalizes_email_and_hashes_password():
    user = User.objects.create_user("  Person@Example.COM ", PASSWORD)
    assert user.email == "person@example.com"
    assert isinstance(user.id, uuid.UUID)
    assert user.check_password(PASSWORD)
    assert not user.is_staff


def test_email_is_required():
    with pytest.raises(ValueError):
        User.objects.create_user("   ")


def test_superuser_flags():
    user = User.objects.create_superuser("admin@example.com", PASSWORD)
    assert user.is_staff and user.is_superuser


def test_email_is_unique_ignoring_case():
    User.objects.create_user("a@example.com")
    with pytest.raises(IntegrityError):
        User.objects.create(email="A@example.com")


def test_admin_user_pages_load(admin_client, admin_user):
    for url in ("add/", f"{admin_user.pk}/change/"):
        assert admin_client.get(f"/admin/accounts/user/{url}").status_code == 200
