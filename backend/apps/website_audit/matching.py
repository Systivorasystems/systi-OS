"""Rule-based service matching. A score is a priority from 1 to 100, not a probability."""

from apps.service_catalog.models import Service

RULES = {
    "no_website": [("web-development", 80, "No website of its own is on record. Confirm this.")],
    "loads": [("website-maintenance-support", 70, "The website did not load.")],
    "https": [("website-maintenance-support", 40, "The website is not served over HTTPS.")],
    "mobile_viewport": [
        ("web-development", 45, "No mobile viewport setting."),
        ("uiux-design", 35, "The page may display poorly on phones."),
    ],
    "title": [("seo-optimization", 30, "The page has no title.")],
    "meta_description": [("seo-optimization", 25, "The page has no meta description.")],
    "contact": [
        ("uiux-design", 30, "No contact option was found."),
        ("web-development", 25, "No contact option was found."),
    ],
    "broken_links": [
        ("website-maintenance-support", 35, "Broken links were found."),
        ("seo-optimization", 15, "Broken links can hurt search visibility."),
    ],
}


def match(findings, wordpress=False):
    """Return [(service, score, reasons)], highest score first."""
    failed = [f["check"] for f in findings if f["outcome"] == "fail"]
    scores = {}
    for check in failed:
        for slug, points, reason in RULES.get(check, []):
            score, reasons = scores.get(slug, (0, []))
            scores[slug] = (score + points, [*reasons, reason])
    if wordpress and failed:
        scores["wordpress-development"] = (40, ["The site uses WordPress and has issues to fix."])
    services = Service.objects.filter(active=True, slug__in=scores)
    matches = [(s, min(scores[s.slug][0], 100), scores[s.slug][1]) for s in services]
    return sorted(matches, key=lambda m: (-m[1], m[0].name))
