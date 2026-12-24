from django.db import migrations

PERMISSIONS = {
    "leads.view": "View own leads",
    "leads.view_all": "View every lead",
    "leads.manage": "Create and update leads",
    "leads.assign": "Assign leads and lift do-not-contact",
    "leads.import": "Manage lead sources and imports",
}


def seed(apps, schema_editor):
    Permission = apps.get_model("accounts", "Permission")
    for codename, description in PERMISSIONS.items():
        module, action = codename.split(".")
        Permission.objects.get_or_create(
            codename=codename,
            defaults={"module": module, "action": action, "description": description},
        )
    Source = apps.get_model("leads", "LeadSource")
    Source.objects.get_or_create(name="Manual entry", defaults={"kind": "manual"})
    Source.objects.get_or_create(name="CSV import", defaults={"kind": "csv"})


class Migration(migrations.Migration):
    dependencies = [("leads", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
