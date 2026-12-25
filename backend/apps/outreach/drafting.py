"""Template drafts only. Every fact comes from stored records; nothing is generated."""

import re

from rest_framework.exceptions import ValidationError

PLACEHOLDER = re.compile(r"\{\{\s*(\w+)\s*\}\}")
ALLOWED = {"business_name", "contact_name", "city", "industry", "finding", "sender_name"}


def check_template(text):
    unknown = set(PLACEHOLDER.findall(text)) - ALLOWED
    if unknown:
        raise ValidationError(f"Unknown placeholders: {', '.join(sorted(unknown))}.")
    if "{{" in PLACEHOLDER.sub("", text):
        raise ValidationError("A placeholder is not written correctly.")
    return text


def render(template, lead, contact, sender):
    """Returns (subject, body, evidence_used). Raises if a needed fact is missing."""
    needed = set(PLACEHOLDER.findall(template.subject + template.body))
    finding = None
    if "finding" in needed:
        finding = lead.evidence.filter(is_hypothesis=False, confidence__gte=0.8).first()
    values = {
        "business_name": lead.business.name,
        "contact_name": contact.name if contact else "there",
        "city": lead.business.city,
        "industry": lead.business.industry,
        "finding": finding.claim if finding else "",
        "sender_name": f"{sender.first_name} {sender.last_name}".strip(),
    }
    values["sender_name"] = values["sender_name"] or "Systivora Systems"
    if missing := sorted(name for name in needed if not values[name]):
        raise ValidationError(f"Missing information: {', '.join(missing)}.")

    def fill(text):
        return PLACEHOLDER.sub(lambda match: values[match[1]], text)

    subject = " ".join(fill(template.subject).split())[:200]
    return subject, fill(template.body), [finding] if finding else []
