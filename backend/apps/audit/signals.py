from django.contrib.auth.signals import user_logged_in, user_logged_out, user_login_failed
from django.dispatch import receiver

from .services import record


@receiver(user_logged_in)
def logged_in(sender, request, user, **kwargs):
    record("auth.login", request=request, actor=user, obj=user)


@receiver(user_logged_out)
def logged_out(sender, request, user, **kwargs):
    if user:
        record("auth.logout", request=request, actor=user, obj=user)


@receiver(user_login_failed)
def login_failed(sender, credentials, request=None, **kwargs):
    email = str(credentials.get("email") or credentials.get("username") or "")[:254]
    record("auth.login_failed", request=request, after={"email": email})
