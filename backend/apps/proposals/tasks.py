from celery import shared_task

from . import services


@shared_task
def expire_proposals():
    return services.expire_old_versions()
