"""A4 PDF for an issued letter (phase 6, package 6.4).

The letter's text was rendered from the company's template when it was issued and is
stored on the request; this only lays that stored text out on the page, so the same
letter always produces the same words.
"""

from __future__ import annotations

import io
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def letter_pdf(company_name: str, subject: str, body: str, reference: str | None = None) -> bytes:
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=25 * mm,
        rightMargin=25 * mm,
        topMargin=25 * mm,
        bottomMargin=25 * mm,
        title=subject,
    )
    styles = getSampleStyleSheet()
    heading = ParagraphStyle("LetterHead", parent=styles["Heading2"], spaceAfter=4)
    title = ParagraphStyle(
        "LetterTitle", parent=styles["Heading3"], alignment=1, spaceBefore=8, spaceAfter=12
    )
    text = ParagraphStyle("LetterBody", parent=styles["BodyText"], fontSize=11, leading=16)
    story = [Paragraph(escape(company_name), heading)]
    if reference:
        # Package 23 (box 17): the letter's reference number, under the company name.
        story.append(Paragraph(f"Ref: {escape(reference)}", text))
    story.append(Paragraph(escape(subject), title))
    for paragraph in body.split("\n\n"):
        story.append(Paragraph(escape(paragraph).replace("\n", "<br/>"), text))
        story.append(Spacer(1, 8))
    doc.build(story)
    return buffer.getvalue()
