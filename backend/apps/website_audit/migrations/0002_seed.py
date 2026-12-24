from django.db import migrations


def seed(apps, schema_editor):
    Permission = apps.get_model("accounts", "Permission")
    Permission.objects.get_or_create(
        codename="website_audit.run",
        defaults={"module": "website_audit", "action": "run", "description": "Run website audits"},
    )


class Migration(migrations.Migration):
    dependencies = [("website_audit", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
