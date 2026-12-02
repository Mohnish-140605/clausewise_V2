from io import BytesIO
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.schemas.compliance import ComplianceAssessmentRead

OUTCOME_LABELS = {
    "compliant": "Compliant",
    "partially_compliant": "Partially Compliant",
    "non_compliant": "Non-Compliant",
    "insufficient_evidence": "Insufficient Evidence",
    "requires_review": "Requires Review",
}


def build_compliance_xlsx(
    assessment: ComplianceAssessmentRead,
    *,
    tender_title: str | None = None,
) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Compliance Matrix"

    header_fill = PatternFill(start_color="172B4D", end_color="172B4D", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    ws.append(["ClauseWise Bid-Readiness Compliance Report"])
    ws["A1"].font = Font(size=14, bold=True, color="172B4D")
    ws.append(["Tender", tender_title or str(assessment.tender_id)])
    ws.append(["Assessment ID", str(assessment.id)])
    ws.append(["Overall Outcome", OUTCOME_LABELS.get(assessment.outcome, assessment.outcome)])
    ws.append(["Generated At", assessment.created_at.isoformat()])
    ws.append([])

    columns = [
        "#",
        "Category",
        "Requirement",
        "Outcome",
        "Source Document & Page",
        "Evidence Citations",
        "Explanation",
    ]
    ws.append(columns)
    header_row = ws.max_row
    for col_idx in range(1, len(columns) + 1):
        cell = ws.cell(row=header_row, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center", wrap_text=True)

    for item in assessment.results:
        citations = "; ".join(
            f"{ev.source_document} (p.{ev.source_page}): {ev.value}"
            for ev in item.evidence_considered
        ) or "None"
        ws.append(
            [
                item.ordinal,
                item.category.replace("_", " ").title(),
                item.requirement_wording,
                OUTCOME_LABELS.get(item.outcome, item.outcome),
                f"{item.requirement_source_document} · p.{item.requirement_source_page}",
                citations,
                item.explanation,
            ]
        )
        for col_idx in range(1, len(columns) + 1):
            ws.cell(row=ws.max_row, column=col_idx).alignment = Alignment(
                vertical="top", wrap_text=True
            )

    widths = [6, 18, 42, 20, 26, 38, 44]
    for idx, width in enumerate(widths, start=1):
        col_letter = ws.cell(row=header_row, column=idx).column_letter
        ws.column_dimensions[col_letter].width = width

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def build_compliance_pdf(
    assessment: ComplianceAssessmentRead,
    *,
    tender_title: str | None = None,
) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
    )
    styles = getSampleStyleSheet()
    body_style = styles["BodyText"]
    body_style.fontSize = 8
    body_style.leading = 10

    story = [
        Paragraph("ClauseWise Bid-Readiness Compliance Report", styles["Title"]),
        Spacer(1, 4),
        Paragraph(
            f"<b>Tender:</b> {escape(tender_title or str(assessment.tender_id))} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Overall Outcome:</b> {escape(OUTCOME_LABELS.get(assessment.outcome, assessment.outcome))} &nbsp;&nbsp;|&nbsp;&nbsp; "
            f"<b>Items:</b> {len(assessment.results)}",
            styles["Normal"],
        ),
        Spacer(1, 8),
    ]

    table_data: list[list[object]] = [
        ["#", "Category", "Requirement", "Outcome", "Evidence & Explanation"]
    ]
    for item in assessment.results:
        citations = "; ".join(
            f"{ev.source_document} (p.{ev.source_page}): {ev.value}"
            for ev in item.evidence_considered
        ) or "No supporting evidence cited."
        detail_html = (
            f"<b>Explanation:</b> {escape(item.explanation)}<br/>"
            f"<b>Tender Source:</b> {escape(item.requirement_source_document)} (p.{item.requirement_source_page})<br/>"
            f"<b>Evidence:</b> {escape(citations)}"
        )
        table_data.append(
            [
                str(item.ordinal),
                Paragraph(escape(item.category.replace("_", " ").title()), body_style),
                Paragraph(escape(item.requirement_wording), body_style),
                Paragraph(escape(OUTCOME_LABELS.get(item.outcome, item.outcome)), body_style),
                Paragraph(detail_html, body_style),
            ]
        )

    table = Table(
        table_data,
        colWidths=[10 * mm, 28 * mm, 82 * mm, 32 * mm, 118 * mm],
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#172B4D")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8.5),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(table)
    doc.build(story)
    return buf.getvalue()
