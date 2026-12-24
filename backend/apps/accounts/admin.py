from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from apps.audit.services import record

from .models import Permission, Role, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    ordering = ("email",)
    filter_horizontal = ("roles", "groups", "user_permissions")
    list_display = ("email", "first_name", "last_name", "is_active", "is_staff")
    search_fields = ("email", "first_name", "last_name")
    readonly_fields = ("last_login", "created_at", "updated_at")
    fieldsets = (
        (None, {"fields": ("email", "password")}),
        ("Profile", {"fields": ("first_name", "last_name")}),
        (
            "Access",
            {
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "roles",
                    "groups",
                    "user_permissions",
                )
            },
        ),
        ("Dates", {"fields": ("last_login", "created_at", "updated_at")}),
    )
    add_fieldsets = ((None, {"fields": ("email", "password1", "password2")}),)

    def save_related(self, request, form, formsets, change):
        user = form.instance
        before = sorted(user.roles.values_list("name", flat=True))
        super().save_related(request, form, formsets, change)
        after = sorted(user.roles.values_list("name", flat=True))
        record(
            "user.admin_saved",
            request=request,
            obj=user,
            before={"roles": before},
            after={"roles": after, "is_active": user.is_active, "superuser": user.is_superuser},
        )


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name", "is_system_role")
    filter_horizontal = ("permissions",)

    def save_related(self, request, form, formsets, change):
        role = form.instance
        before = sorted(role.permissions.values_list("codename", flat=True))
        super().save_related(request, form, formsets, change)
        after = sorted(role.permissions.values_list("codename", flat=True))
        record(
            "role.admin_saved",
            request=request,
            obj=role,
            before={"permissions": before},
            after={"permissions": after},
        )

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.is_system_role) and super().has_delete_permission(request, obj)

    def get_actions(self, request):
        return {}


@admin.register(Permission)
class PermissionAdmin(admin.ModelAdmin):
    list_display = ("codename", "description")
