from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

SECTIONS = (
    ("Introduction", "introduction"),
    ("Scope", "scope"),
    ("Deliverables", "deliverables"),
)
TERMS = (("Timeline", "timeline"), ("Assumptions", "assumptions"), ("Exclusions", "exclusions"))


def build(version):
    """Only approved wording reaches the client; anything else is marked on every page."""
    styles = getSampleStyleSheet()
    body, heading = styles["BodyText"], styles["Heading2"]

    def text(value, style=body):
        # Escaped, so typed text can never act as PDF markup.
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)

    parties = version.parties or {
        "company": {"name": "Systivora Systems"},
        "client": {"name": version.proposal.deal.lead.business.name},
        "title": version.proposal.title,
    }
    company, client = parties["company"], parties["client"]
    story = [
        text(company["name"], styles["Title"]),
        text(" | ".join(filter(None, (company.get(k) for k in ("email", "phone", "website"))))),
        text(parties["title"], heading),
        text(f"{version.proposal.number}, version {version.number}"),
        text(f"Prepared for: {client['name']}"),
        text(f"Valid until: {version.valid_until or 'not set'}"),
    ]

    def section(title, value):
        if value:
            story.extend([text(title, heading), text(value)])

    for title, field in SECTIONS:
        section(title, getattr(version, field))
    section(
        "Milestones",
        "\n".join(
            " - ".join(filter(None, (m["title"], m.get("due", "")))) for m in version.milestones
        ),
    )

    rows = [["Description", "Qty", "Unit price", "Tax %", "Amount"]]
    for line in version.lines.all():
        rows.append(
            [
                text(line.description),
                f"{line.quantity:,.2f}",
                f"{line.unit_price:,.2f}",
                f"{line.tax_rate:,.2f}",
                f"{line.line_total:,.2f}",
            ]
        )
    rows.append(["Subtotal", "", "", "", f"{version.subtotal:,.2f}"])
    if version.discount:
        rows.append(["Discount", "", "", "", f"-{version.discount:,.2f}"])
    rows.append(["Tax", "", "", "", f"{version.tax_total:,.2f}"])
    rows.append([f"Total ({version.currency})", "", "", "", f"{version.total:,.2f}"])
    table = Table(rows, colWidths=[200, 45, 90, 45, 90], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ]
        )
    )
    story.extend([Spacer(1, 12), text(f"Prices in {version.currency}", heading), table])
    section(
        "Payment schedule",
        "\n".join(f"{p['label']}: {p['percent']}%" for p in version.payment_schedule),
    )
    for title, field in TERMS:
        section(title, getattr(version, field))

    watermark = {"draft": "DRAFT - NOT APPROVED"}.get(version.status)
    if version.status in ("superseded", "expired", "rejected"):
        watermark = version.status.upper()

    def stamp(canvas, document):
        if not watermark:
            return
        canvas.saveState()
        canvas.setFont("Helvetica-Bold", 36)
        canvas.setFillColorRGB(0.8, 0.2, 0.2, alpha=0.25)
        canvas.translate(A4[0] / 2, A4[1] / 2)
        canvas.rotate(45)
        canvas.drawCentredString(0, 0, watermark)
        canvas.restoreState()

    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=parties["title"]).build(
        story, onFirstPage=stamp, onLaterPages=stamp
    )
    return buffer.getvalue()
