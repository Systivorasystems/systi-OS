from django.db import migrations

ROLES = (
    "Super Admin",
    "Management",
    "Sales",
    "Project Manager",
    "Developer",
    "Designer",
    "Finance",
)
PERMISSIONS = {
    "accounts.view_users": "View users and roles",
    "accounts.manage_users": "Create and update users",
    "accounts.manage_roles": "Assign roles to users",
    "audit.view_logs": "View the audit history",
}


def seed(apps, schema_editor):
    Role = apps.get_model("accounts", "Role")
    Permission = apps.get_model("accounts", "Permission")
    for name in ROLES:
        Role.objects.get_or_create(name=name, defaults={"is_system_role": True})
    for codename, description in PERMISSIONS.items():
        module, action = codename.split(".")
        Permission.objects.get_or_create(
            codename=codename,
            defaults={"module": module, "action": action, "description": description},
        )


class Migration(migrations.Migration):
    dependencies = [("accounts", "0002_permission_role_user_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
