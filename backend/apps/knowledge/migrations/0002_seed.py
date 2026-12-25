from django.db import migrations

PERMISSIONS = {
    "knowledge.view": "Read approved knowledge articles",
    "knowledge.manage": "Write and edit knowledge articles",
    "knowledge.approve": "Approve and archive knowledge articles",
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
    dependencies = [("knowledge", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
