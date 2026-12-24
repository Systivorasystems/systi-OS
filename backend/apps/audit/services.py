from .models import AuditLog


def record(action, *, request=None, actor=None, obj=None, before=None, after=None):
    if actor is None and request is not None and request.user.is_authenticated:
        actor = request.user
    return AuditLog.objects.create(
        action=action,
        actor=actor,
        object_type=obj._meta.label if obj else "",
        object_id=str(obj.pk) if obj else "",
        before=before,
        after=after,
        ip_address=request.META.get("REMOTE_ADDR") if request else None,
    )
