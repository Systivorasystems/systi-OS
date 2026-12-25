from celery import shared_task
from django.utils import timezone

from . import services
from .models import Message


@shared_task
def send_message(message_id):
    services.deliver(message_id)


@shared_task
def run_schedule():
    services.create_due_follow_ups()
    due = Message.objects.filter(
        status="approved", scheduled_for__lte=timezone.now(), campaign__is_paused=False
    )
    for message_id in list(due.values_list("pk", flat=True)[:100]):
        services.deliver(message_id)
