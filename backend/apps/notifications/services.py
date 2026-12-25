import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q

from apps.accounts.models import User

from .models import Notification, NotificationPreference

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


def users_with_code(codename):
    """Active users who hold a permission through a role, plus superusers."""
    return User.objects.filter(
        Q(is_superuser=True) | Q(roles__permissions__codename=codename), is_active=True
    ).distinct()


def preference(user, kind):
    """Saved choice, or the default: shown in the app, not emailed."""
    return NotificationPreference.objects.filter(user=user, kind=kind).first() or (
        NotificationPreference(user=user, kind=kind)
    )


def notify(*, user, kind, key, title, body=""):
    """Returns True when a new notification was made."""
    choice = preference(user, kind)
    if not user.is_active or not (choice.in_app or choice.email):
        return False
    _, created = Notification.objects.get_or_create(
        user=user,
        dedupe_key=key,
        defaults={
            "kind": kind,
            "title": title[:250],
            "body": body,
            "in_app": choice.in_app,
            "email_status": "pending" if choice.email else "none",
        },
    )
    return created


def send_pending_emails(limit=200):
    """Sends waiting emails. A failure is retried on a later run, up to MAX_ATTEMPTS."""
    pending = list(
        Notification.objects.filter(email_status="pending")
        .order_by("created_at")
        .values_list("pk", flat=True)[:limit]
    )
    sent = 0
    for pk in pending:
        with transaction.atomic():
            # The row lock stops two workers from sending the same email.
            item = (
                Notification.objects.select_for_update(skip_locked=True, of=("self",))
                .select_related("user")
                .filter(pk=pk, email_status="pending")
                .first()
            )
            if not item:
                continue
            if not item.user.is_active:
                item.email_status = "failed"
                item.save(update_fields=["email_status", "updated_at"])
                continue
            item.email_attempts += 1
            try:
                send_mail(
                    item.title,
                    item.body or item.title,
                    settings.DEFAULT_FROM_EMAIL,
                    [item.user.email],
                )
            except Exception:
                logger.exception("Notification email %s failed", item.pk)
                if item.email_attempts >= MAX_ATTEMPTS:
                    item.email_status = "failed"
            else:
                item.email_status = "sent"
                sent += 1
            item.save(update_fields=["email_status", "email_attempts", "updated_at"])
    return sent
