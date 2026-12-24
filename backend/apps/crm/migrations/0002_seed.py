from django.db import migrations

PERMISSIONS = {
    "crm.view": "View own deals, contacts and activities",
    "crm.view_all": "View every deal, contact and activity",
    "crm.manage": "Create and update deals, contacts and activities",
    "crm.stages": "Configure pipeline stages",
    "clients.view": "View own clients",
    "clients.view_all": "View every client",
}

STAGES = [
    "New", "Researching", "Qualified", "Contact Ready", "Contacted", "Replied",
    "Meeting", "Proposal", "Negotiation", "Won", "Lost", "Nurture",
]


def seed(apps, schema_editor):
    Permission = apps.get_model("accounts", "Permission")
    for codename, description in PERMISSIONS.items():
        module, action = codename.split(".")
        Permission.objects.get_or_create(
            codename=codename,
            defaults={"module": module, "action": action, "description": description},
        )
    Stage = apps.get_model("crm", "PipelineStage")
    for position, name in enumerate(STAGES, start=1):
        kind = {"Won": "won", "Lost": "lost"}.get(name, "open")
        Stage.objects.get_or_create(name=name, defaults={"position": position * 10, "kind": kind})


class Migration(migrations.Migration):
    dependencies = [("crm", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
