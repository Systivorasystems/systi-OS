from datetime import timedelta
from email.utils import make_msgid
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.core.mail import EmailMessage, get_connection
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit.services import record
from apps.crm.models import Activity
from apps.organization.models import CompanyProfile

from . import drafting
from .models import Message, Suppression

PENDING = ("draft", "approved")
SALT = "outreach.unsubscribe"


def blocked_reason(lead, recipient):
    """Why this lead must not be emailed now, or None."""
    if lead.do_not_contact:
        return "Lead is marked do-not-contact."
    if lead.status != "qualified":
        return "Lead is not qualified."
    if Suppression.objects.filter(email=recipient.lower()).exists():
        return "Address is suppressed."
    if Message.objects.filter(lead=lead, status="replied").exists():
        return "This lead has already replied."
    return None


def cancel(messages, reason):
    return messages.filter(status__in=PENDING).update(
        status="cancelled", error=reason, scheduled_for=None, updated_at=timezone.now()
    )


def make_draft(campaign, lead, contact, sender, step=0):
    recipient = ((contact.email if contact else "") or lead.business.public_email).lower()
    if not recipient:
        raise ValidationError("No email address.")
    if reason := blocked_reason(lead, recipient):
        raise ValidationError(reason)
    template = campaign.follow_up_template if step else campaign.template
    subject, body, evidence = drafting.render(template, lead, contact, sender)
    message, created = Message.objects.get_or_create(
        campaign=campaign,
        lead=lead,
        step=step,
        defaults={
            "contact": contact,
            "recipient": recipient,
            "subject": subject,
            "body": body,
        },
    )
    if not created:
        raise ValidationError("A message already exists for this lead in this campaign.")
    message.evidence.set(evidence)
    return message


@transaction.atomic
def approve(campaign, message_ids, user, request):
    ids = set(message_ids)
    messages = list(
        Message.objects.select_for_update().filter(campaign=campaign, pk__in=ids, status="draft")
    )
    if len(messages) != len(ids):
        raise ValidationError({"messages": ["Only drafts in this campaign can be approved."]})
    for message in messages:
        message.status, message.approved_by = "approved", user
        message.approved_at = timezone.now()
        message.save(update_fields=["status", "approved_by", "approved_at", "updated_at"])
        record("outreach.approved", request=request, obj=message)
    return len(messages)


def next_send_time(campaign, now=None):
    """The first moment at or after `now` inside the campaign's sending window."""
    profile = CompanyProfile.objects.first()
    zone = ZoneInfo(profile.timezone if profile else "Asia/Karachi")
    moment = (now or timezone.now()).astimezone(zone)
    for _ in range(24 * 8):
        open_day = not campaign.weekdays_only or moment.weekday() < 5
        if open_day and campaign.send_start_hour <= moment.hour < campaign.send_end_hour:
            return moment
        moment = moment.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    raise ValidationError("This campaign has no sending window.")


def unsubscribe_url(message):
    token = signing.dumps(str(message.pk), salt=SALT)
    return f"{settings.PUBLIC_API_URL.rstrip('/')}/api/v1/outreach/unsubscribe/{token}/"


def _claim(message_id):
    """Move one approved message to `sending`. Only one worker can win."""
    with transaction.atomic():
        message = (
            Message.objects.select_for_update(of=("self",))
            .select_related("campaign", "lead")
            .filter(pk=message_id, status="approved", scheduled_for__lte=timezone.now())
            .first()
        )
        if not message or message.campaign.is_paused:
            return None
        if reason := blocked_reason(message.lead, message.recipient):
            cancel(Message.objects.filter(pk=message.pk), reason)
            return None
        now = timezone.now()
        later = next_send_time(message.campaign, now)
        if later > now:
            message.scheduled_for = later
            message.save(update_fields=["scheduled_for", "updated_at"])
            return None
        message.status = "sending"
        message.save(update_fields=["status", "updated_at"])
        return message


def deliver(message_id):
    message = _claim(message_id)
    if not message:
        return
    url = unsubscribe_url(message)
    provider_id = make_msgid(domain="systivora.local")
    backend = None if settings.OUTREACH_LIVE else settings.OUTREACH_TEST_BACKEND
    try:
        EmailMessage(
            subject=message.subject,
            body=f"{message.body}\n\n--\nTo stop these emails: {url}",
            from_email=settings.DEFAULT_FROM_EMAIL,
            to=[message.recipient],
            headers={
                "Message-ID": provider_id,
                "List-Unsubscribe": f"<{url}>",
                "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
            },
            connection=get_connection(backend),
        ).send()
    except Exception as error:
        # No automatic retry: the provider may have accepted it, and twice is worse than never.
        Message.objects.filter(pk=message.pk).update(
            status="failed", error=type(error).__name__, updated_at=timezone.now()
        )
        record("outreach.failed", obj=message)
        return
    with transaction.atomic():
        Message.objects.filter(pk=message.pk).update(
            status="sent",
            sent_at=timezone.now(),
            provider_message_id=provider_id,
            updated_at=timezone.now(),
        )
        Activity.objects.create(
            lead_id=message.lead_id,
            contact_id=message.contact_id,
            kind="email",
            summary=f"Sent: {message.subject}",
            created_by_id=message.approved_by_id,
        )
        record("outreach.sent", actor=message.approved_by, obj=message)


@transaction.atomic
def suppress(email, reason, note="", request=None):
    email = email.strip().lower()
    item, _ = Suppression.objects.get_or_create(
        email=email, defaults={"reason": reason, "note": note}
    )
    cancel(Message.objects.filter(recipient=email), "Address is suppressed.")
    record("outreach.suppressed", request=request, obj=item, after={"reason": reason})
    return item


@transaction.atomic
def apply_outcome(message, kind, request=None):
    message = Message.objects.select_for_update().get(pk=message.pk)
    if message.status not in ("sending", "sent", "replied", "bounced"):
        raise ValidationError({"outcome": ["This message was never sent."]})
    if kind == "replied":
        message.status = "replied"
        cancel(Message.objects.filter(lead_id=message.lead_id), "Lead replied.")
    elif kind == "bounced":
        message.status = "bounced"
        suppress(message.recipient, "bounce", request=request)
    else:
        reason = "complaint" if kind == "complaint" else "opt_out"
        suppress(message.recipient, reason, request=request)
    message.save(update_fields=["status", "updated_at"])
    record("outreach.outcome", request=request, obj=message, after={"kind": kind})
    return message


def create_due_follow_ups():
    created = 0
    sent = Message.objects.filter(
        status="sent",
        campaign__is_paused=False,
        campaign__follow_up_template__isnull=False,
    ).select_related("campaign__follow_up_template", "lead__business", "contact", "approved_by")
    for message in sent.iterator(chunk_size=200):
        campaign, step = message.campaign, message.step + 1
        if step > campaign.max_follow_ups:
            continue
        if message.sent_at > timezone.now() - timedelta(days=campaign.follow_up_days):
            continue
        if Message.objects.filter(campaign=campaign, lead=message.lead, step=step).exists():
            continue
        try:
            with transaction.atomic():
                follow_up = make_draft(
                    campaign, message.lead, message.contact, message.approved_by, step
                )
                # Always the address that received the first email.
                follow_up.recipient = message.recipient
                follow_up.save(update_fields=["recipient", "updated_at"])
                if blocked_reason(message.lead, message.recipient):
                    raise ValidationError("Blocked.")
                if not campaign.follow_ups_need_approval:
                    follow_up.status = "approved"
                    follow_up.approved_by = message.approved_by
                    follow_up.approved_at = follow_up.scheduled_for = timezone.now()
                    follow_up.save()
                created += 1
        except ValidationError:
            continue  # Blocked or missing information: nothing is sent.
    return created
