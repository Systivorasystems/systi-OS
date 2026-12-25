from django.db import migrations

PERMISSIONS = {
    "outreach.view": "View own campaigns and messages",
    "outreach.view_all": "View every campaign and message",
    "outreach.manage": "Create templates, campaigns and drafts",
    "outreach.approve": "Approve messages",
    "outreach.send": "Send approved messages",
    "outreach.suppressions": "Remove addresses from the suppression list",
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
    dependencies = [("outreach", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
