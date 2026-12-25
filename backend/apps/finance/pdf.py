from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from apps.organization.models import CompanyProfile


def build(invoice):
    styles = getSampleStyleSheet()

    def text(value, style="BodyText"):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), styles[style])

    profile = CompanyProfile.objects.first()
    bill_to = invoice.bill_to or {"name": invoice.client.name}
    title = f"Invoice {invoice.number}" if invoice.number else "DRAFT - NOT AN INVOICE"
    if invoice.status == "void":
        title += " (VOID)"
    story = [
        text(profile.name if profile else "Systivora Systems", "Title"),
        text(title, "Heading2"),
        text("Bill to: " + "\n".join(filter(None, bill_to.values()))),
        text(f"Issue date: {invoice.issue_date or '-'}    Due date: {invoice.due_date}"),
        Spacer(1, 12),
    ]
    rows = [["Description", "Qty", "Unit price", "Tax %", "Amount"]]
    for line in invoice.lines.all():
        rows.append(
            [
                text(line.description),
                f"{line.quantity:,.2f}",
                f"{line.unit_price:,.2f}",
                f"{line.tax_rate:,.2f}",
                f"{line.line_total:,.2f}",
            ]
        )
    for label, amount in (
        ("Subtotal", invoice.subtotal),
        ("Tax", invoice.tax_total),
        (f"Total ({invoice.currency})", invoice.total),
        ("Paid", invoice.amount_paid),
        ("Balance due", invoice.total - invoice.amount_paid),
    ):
        rows.append([label, "", "", "", f"{amount:,.2f}"])
    table = Table(rows, colWidths=[200, 45, 90, 45, 90], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    if invoice.notes:
        story.extend([text("Notes", "Heading3"), text(invoice.notes)])
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title).build(story)
    return buffer.getvalue()
