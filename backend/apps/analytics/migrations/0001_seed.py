from django.db import migrations

PERMISSIONS = {
    "analytics.view": "View company-wide sales, delivery and support reports",
    "analytics.view_finance": "View company-wide finance reports",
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
    dependencies = [("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
