from django.db import migrations
from django.utils.text import slugify

# name, capabilities, technologies, buyer signals
SERVICES = [
    ("Web Development", ["Responsive websites"],
     ["React", "Next.js", "TypeScript", "Tailwind CSS", "Node.js"],
     ["No website", "Outdated user experience", "Poor mobile experience"]),
    ("Software Development", ["Custom applications", "Backend systems"],
     ["Python", "PostgreSQL", "MongoDB"],
     ["Manual workflows", "Heavy spreadsheet use", "Disconnected systems"]),
    ("E-Commerce Solutions", ["Online storefronts", "Payment setup"],
     ["Shopify", "WooCommerce", "Stripe"], ["No capable online store or checkout"]),
    ("Mobile App Development", ["Cross-platform mobile apps", "Native mobile apps"], [],
     ["Needs mobile customer journeys or field apps"]),
    ("UI/UX Design", ["Wireframes", "User flows", "Interface design"], ["Figma", "Adobe XD"],
     ["Usability or conversion problems"]),
    ("Graphic Design & Branding", ["Visual assets", "Brand collateral"],
     ["Photoshop", "Illustrator"], ["New business", "Inconsistent visual identity"]),
    ("WordPress Development", ["Custom themes", "Elementor builds", "PHP integrations"],
     ["WordPress", "Elementor", "PHP"], ["WordPress site needs a build or repair"]),
    ("Website Maintenance & Support",
     ["Updates", "Backups", "Uptime monitoring", "Deployment help"], [],
     ["Website needs reliability, updates or post-launch fixes"]),
    ("SEO Optimization", ["Search visibility", "On-page SEO"], ["Google Search Console"],
     ["Weak organic visibility", "Technical SEO issues"]),
    ("Video Editing & Digital Solutions", ["Post-production", "Motion graphics"],
     ["Premiere Pro", "After Effects", "DaVinci Resolve"], ["Needs promotional video content"]),
]
PERMISSIONS = {
    "catalog.view": "View the service catalog and company profile",
    "catalog.manage": "Create and update catalog records",
    "catalog.manage_pricing": "Change pricing models and price rules",
    "organization.manage": "Update the company profile",
}
STEPS = ["Onboarding", "Delivery", "Review", "Approval", "Closure"]


def seed(apps, schema_editor):
    get = lambda name: apps.get_model("service_catalog", name)
    Permission = apps.get_model("accounts", "Permission")
    for codename, description in PERMISSIONS.items():
        module, action = codename.split(".")
        Permission.objects.get_or_create(
            codename=codename,
            defaults={"module": module, "action": action, "description": description},
        )
    Company = apps.get_model("organization", "CompanyProfile")
    if not Company.objects.exists():
        Company.objects.create(name="Systivora Systems")
    template, _ = get("DeliveryTemplate").objects.get_or_create(
        name="Standard delivery",
        defaults={
            "stages": STEPS,
            "support_terms": "30-day post-launch bug-fix support on delivered work.",
        },
    )
    for name, capabilities, technologies, signals in SERVICES:
        service, created = get("Service").objects.get_or_create(
            name=name,
            defaults={
                "slug": slugify(name),
                "opportunity_signals": signals,
                "delivery_template": template,
            },
        )
        if not created:
            continue
        service.capabilities.set(
            [get("Capability").objects.get_or_create(name=n)[0] for n in capabilities]
        )
        service.technologies.set(
            [get("Technology").objects.get_or_create(name=n)[0] for n in technologies]
        )


class Migration(migrations.Migration):
    dependencies = [
        ("service_catalog", "0001_initial"),
        ("organization", "0001_initial"),
        ("accounts", "0003_seed_roles"),
    ]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
