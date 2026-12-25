from django.db import migrations

PERMISSIONS = {
    "support.view": "View own support tickets and maintenance plans",
    "support.view_all": "View every ticket and maintenance plan",
    "support.manage": "Create and update tickets and maintenance plans",
}


def seed(apps, schema_editor):
    Permission = apps.get_model("accounts", "Permission")
    for codename, description in PERMISSIONS.items():
        module, action = codename.split(".")
        Permission.objects.get_or_create(
            codename=codename,
            defaults={"module": module, "action": action, "description": description},
        )


class Migration(migrations.Migration):
    dependencies = [("support", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
