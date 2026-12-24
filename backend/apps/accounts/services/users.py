from django.db import transaction
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.audit.services import record


def _snapshot(user):
    return {
        "email": user.email,
        "is_active": user.is_active,
        "roles": sorted(user.roles.values_list("name", flat=True)),
    }


def _check_role_change(actor, old_roles, new_roles, target):
    changed = set(old_roles) ^ set(new_roles)
    if not changed or actor.is_superuser:
        return
    if not actor.has_code("accounts.manage_roles") or target == actor:
        raise PermissionDenied("You cannot change these roles.")
    # Nobody may grant or remove a permission they do not hold themselves.
    held = actor.permission_codes()
    for role in changed:
        if not set(role.permissions.values_list("codename", flat=True)) <= held:
            raise PermissionDenied("That role has permissions you do not hold.")


@transaction.atomic
def save_user(*, request, data, user=None):
    data = dict(data)
    roles = data.pop("roles", None)
    password = data.pop("password", None)
    creating = user is None
    before = None if creating else _snapshot(user)
    old_roles = [] if creating else list(user.roles.all())
    if roles is not None:
        _check_role_change(request.user, old_roles, roles, user)
    if creating:
        user = User.objects.create_user(data.pop("email"), password, **data)
    else:
        for field, value in data.items():
            setattr(user, field, value)
        user.save()
    if roles is not None:
        user.roles.set(roles)
    record(
        "user.created" if creating else "user.updated",
        request=request,
        obj=user,
        before=before,
        after=_snapshot(user),
    )
    return user
