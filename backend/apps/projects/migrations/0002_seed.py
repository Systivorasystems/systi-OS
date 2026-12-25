from django.db import migrations

PERMISSIONS = {
    "projects.view": "View projects you manage, belong to or have tasks in",
    "projects.view_all": "View every project",
    "projects.manage": "Create and run projects, review work and decide changes",
    "tasks.work": "Update own tasks, log time and submit deliverables",
    "clients.manage": "Create and update clients and onboarding",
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
    dependencies = [("projects", "0001_initial"), ("accounts", "0003_seed_roles")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
