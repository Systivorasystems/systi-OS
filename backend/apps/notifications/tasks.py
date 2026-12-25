from celery import shared_task

from . import reminders, services


@shared_task
def daily_reminders() -> int:
    return reminders.daily_reminders()


@shared_task
def weekly_briefing() -> int:
    return reminders.weekly_briefing()


@shared_task
def send_emails() -> int:
    return services.send_pending_emails()
