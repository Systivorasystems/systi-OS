"""Endpoints with no login: the unsubscribe link and the provider webhook."""

import hashlib
import hmac
import json

from django.conf import settings
from django.core import signing
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods, require_POST
from rest_framework.exceptions import ValidationError as APIValidationError

from . import services
from .models import Message, WebhookEvent

PAGE = "<!doctype html><meta charset=utf-8><title>Email preferences</title><p>{}</p>"
FORM = '<form method="post"><button>Stop these emails</button></form>'


@csrf_exempt  # The signed token is the proof; mail apps post here without a cookie.
@require_http_methods(["GET", "POST"])
def unsubscribe(request, token):
    try:
        message_id = signing.loads(token, salt=services.SALT)
        message = Message.objects.get(pk=message_id)
    except (signing.BadSignature, Message.DoesNotExist):
        return HttpResponse(PAGE.format("This link is not valid."), status=404)
    if request.method == "GET":  # Mail scanners open links, so GET changes nothing.
        return HttpResponse(PAGE.format(FORM))
    services.suppress(message.recipient, "opt_out", "Unsubscribe link")
    return HttpResponse(PAGE.format("You will not receive more emails from us."))


@csrf_exempt
@require_POST
def email_webhook(request):
    secret = settings.OUTREACH_WEBHOOK_SECRET
    expected = hmac.new(secret.encode(), request.body, hashlib.sha256).hexdigest()
    given = request.headers.get("X-Signature", "")
    if not secret or not hmac.compare_digest(expected.encode(), given.encode()):
        return JsonResponse({"code": "permission_denied"}, status=403)
    try:
        data = json.loads(request.body)
        event_id, kind, provider_id = str(data["id"]), data["type"], data["message_id"]
        if kind not in ("replied", "bounced", "complaint", "opt_out") or not provider_id:
            raise ValueError
        with transaction.atomic():
            _, new = WebhookEvent.objects.get_or_create(
                event_id=event_id[:200], defaults={"kind": kind}
            )
            message = Message.objects.filter(provider_message_id=provider_id).first()
            if new and message:
                services.apply_outcome(message, kind)
    except (ValueError, KeyError, TypeError, ValidationError, APIValidationError):
        return JsonResponse({"code": "validation_error"}, status=400)
    return JsonResponse({"status": "ok"})
