from django.db import migrations

PERMISSIONS = {
    "proposals.view": "View proposals on own deals",
    "proposals.view_all": "View every proposal",
    "proposals.manage": "Create and revise proposals and record outcomes",
    "proposals.approve": "Approve proposal versions",
    "proposals.discount": "Approve discounts and prices or tax below the catalog",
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
    dependencies = [("proposals", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
