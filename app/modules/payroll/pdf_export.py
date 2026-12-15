# ruff: noqa: E501
"""PDF generation for payslips, tax computation worksheets, and salary certificates.

Generates standard A4 PDF documents matching official payroll layouts using ReportLab.
"""

import io
import os
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.payroll_packs import PACKS

#: WP34: every currency symbol a pack prints, so the chosen font must draw them all.
_SYMBOL_CHARS = frozenset("".join(p.currency_symbol for p in PACKS.values()).strip())


_FONT_INITIALIZED = False
_SANS_REGULAR = "Helvetica"
_SANS_BOLD = "Helvetica-Bold"
_SANS_OBLIQUE = "Helvetica-Oblique"

_CANDIDATE_FONTS = [
    (
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/SFNS.ttf",
        "/System/Library/Fonts/SFNSItalic.ttf",
    ),
    (
        "/System/Library/Fonts/Geneva.ttf",
        "/System/Library/Fonts/Geneva.ttf",
        "/System/Library/Fonts/Geneva.ttf",
    ),
    (
        "/System/Library/Fonts/SFCompact.ttf",
        "/System/Library/Fonts/SFCompact.ttf",
        "/System/Library/Fonts/SFCompactItalic.ttf",
    ),
    (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
    ),
    (
        "/usr/share/fonts/truetype/freefont/FreeSans.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansOblique.ttf",
    ),
]


def _ensure_unicode_fonts() -> tuple[str, str, str]:
    global _FONT_INITIALIZED, _SANS_REGULAR, _SANS_BOLD, _SANS_OBLIQUE
    if _FONT_INITIALIZED:
        return _SANS_REGULAR, _SANS_BOLD, _SANS_OBLIQUE
    for norm, bold, obl in _CANDIDATE_FONTS:
        if os.path.exists(norm):
            try:
                tf = TTFont("AppUnicodeSans", norm)
                if all(ord(ch) in tf.face.charToGlyph for ch in _SYMBOL_CHARS):
                    pdfmetrics.registerFont(tf)
                    pdfmetrics.registerFont(
                        TTFont("AppUnicodeSans-Bold", bold if os.path.exists(bold) else norm)
                    )
                    pdfmetrics.registerFont(
                        TTFont("AppUnicodeSans-Oblique", obl if os.path.exists(obl) else norm)
                    )
                    pdfmetrics.registerFontFamily(
                        "AppUnicodeSans",
                        normal="AppUnicodeSans",
                        bold="AppUnicodeSans-Bold",
                        italic="AppUnicodeSans-Oblique",
                    )
                    _SANS_REGULAR = "AppUnicodeSans"
                    _SANS_BOLD = "AppUnicodeSans-Bold"
                    _SANS_OBLIQUE = "AppUnicodeSans-Oblique"
                    break
            except Exception:
                pass
    _FONT_INITIALIZED = True
    return _SANS_REGULAR, _SANS_BOLD, _SANS_OBLIQUE


def _fmt_money(val: Any, symbol: str) -> str:
    """An amount with its currency symbol (WP34: always the company's, never a default)."""
    if val is None or val == "":
        return f"{symbol}0.00"
    try:
        d = Decimal(str(val))
        return f"{symbol}{d:,.2f}"
    except Exception:
        return f"{symbol}{val}"


def generate_payslip_pdf(
    company_name: str,
    company_address: str,
    company_city_pin: str,
    period_title: str,
    employee_details: list[tuple[str, str]],
    net_payable: str,
    paid_days: str,
    lop_days: str,
    earnings: list[tuple[str, str]],
    deductions: list[tuple[str, str]],
    reimbursements: str,
    net_pay_words: str,
    currency_symbol: str,
    *,
    layout: str = "standard",
    options: dict[str, Any] | None = None,
    logo: bytes | None = None,
    earnings_ytd: list[str | None] | None = None,
    deductions_ytd: list[str | None] | None = None,
    gross_total: str | None = None,
    deductions_total: str | None = None,
    gross_ytd: str | None = None,
    deductions_ytd_total: str | None = None,
    employer_contributions: list[tuple[str, str]] | None = None,
    has_reimbursements: bool = False,
) -> bytes:
    """A payslip PDF in the company's chosen layout and options (Settings, Payroll,
    Payslip and letter templates). Amounts arrive formatted with ``currency_symbol``
    (WP27: the company's country's currency); YTD lists line up with ``earnings`` and
    ``deductions``."""
    from app.core.document_layouts import DOCUMENT_KINDS, default_options
    from app.modules.payroll.document_render import Line, PayslipDoc, render_payslip

    opts = options if options is not None else default_options(DOCUMENT_KINDS["payslip"])
    e_ytd = earnings_ytd or [None] * len(earnings)
    d_ytd = deductions_ytd or [None] * len(deductions)

    def total(lines: list[tuple[str, str]]) -> str:
        value = sum(
            (
                Decimal(str(amt).replace(currency_symbol, "").replace(",", "").strip() or "0")
                for _, amt in lines
            ),
            Decimal("0.00"),
        )
        return _fmt_money(value, currency_symbol)

    doc = PayslipDoc(
        company_name=company_name,
        address_lines=[line for line in (company_address, company_city_pin) if line],
        title=f"Payslip for the month of {period_title}",
        details=employee_details,
        net_pay=net_payable,
        net_label="Total Net Pay",
        days_line=f"Paid days: {paid_days} | LOP days: {lop_days}",
        earnings=[Line(n, a, y) for (n, a), y in zip(earnings, e_ytd, strict=False)],
        deductions=[Line(n, a, y) for (n, a), y in zip(deductions, d_ytd, strict=False)],
        gross_total=gross_total or total(earnings),
        deductions_total=deductions_total or total(deductions),
        gross_ytd=gross_ytd,
        deductions_ytd=deductions_ytd_total,
        employer_contributions=[Line(n, a) for n, a in (employer_contributions or [])],
        reimbursements=reimbursements if has_reimbursements else None,
        net_words=net_pay_words,
        net_formula=(
            "Gross Earnings - Total Deductions + Reimbursements"
            if has_reimbursements
            else "Gross Earnings - Total Deductions"
        ),
    )
    return render_payslip(doc, layout, opts, logo)


def generate_tax_worksheet_pdf(
    company_name: str,
    company_address: str,
    company_city_pin: str,
    period_title: str,
    financial_year: str,
    regime: str,
    employee_name: str,
    designation: str,
    pan: str,
    gross_income_rows: list[tuple[str, str]],
    net_taxable_income: str,
    tax_liability_rows: list[tuple[str, str]],
    total_tax_payable: str,
    monthly_tds: str,
    tax_id_label: str = "Tax ID",
) -> bytes:
    """Renders a single-page official Tax Computation Worksheet PDF."""
    font_reg, font_bold, font_oblique = _ensure_unicode_fonts()
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=36,
        rightMargin=36,
        topMargin=36,
        bottomMargin=36,
    )
    styles = getSampleStyleSheet()

    header_title_style = ParagraphStyle(
        "HeaderTitle",
        parent=styles["Normal"],
        fontSize=15,
        leading=18,
        fontName=font_bold,
        textColor=colors.HexColor("#0f172a"),
    )
    header_sub_style = ParagraphStyle(
        "HeaderSub",
        parent=styles["Normal"],
        fontSize=8.5,
        leading=12,
        fontName=font_reg,
        textColor=colors.HexColor("#64748b"),
    )
    period_style = ParagraphStyle(
        "PeriodStyle",
        parent=styles["Normal"],
        alignment=2,
        fontSize=9,
        leading=13,
        fontName=font_bold,
        textColor=colors.HexColor("#0f172a"),
    )
    period_sub_style = ParagraphStyle(
        "PeriodSubStyle",
        parent=styles["Normal"],
        alignment=2,
        fontSize=7.5,
        leading=10,
        fontName=font_reg,
        textColor=colors.HexColor("#64748b"),
    )
    section_title = ParagraphStyle(
        "SectionTitle",
        parent=styles["Normal"],
        fontSize=9.5,
        leading=13,
        fontName=font_bold,
        textColor=colors.HexColor("#0f172a"),
    )
    cell_label = ParagraphStyle(
        "CellLabel",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        fontName=font_reg,
        textColor=colors.HexColor("#334155"),
    )
    cell_label_bold = ParagraphStyle(
        "CellLabelBold",
        parent=styles["Normal"],
        fontSize=8,
        leading=11,
        fontName=font_bold,
        textColor=colors.HexColor("#0f172a"),
    )
    cell_num = ParagraphStyle(
        "CellNum",
        parent=styles["Normal"],
        alignment=2,
        fontSize=8,
        leading=11,
        fontName=font_reg,
        textColor=colors.HexColor("#1e293b"),
    )
    cell_num_bold = ParagraphStyle(
        "CellNumBold",
        parent=styles["Normal"],
        alignment=2,
        fontSize=8,
        leading=11,
        fontName=font_bold,
        textColor=colors.HexColor("#0f172a"),
    )
    footer_style = ParagraphStyle(
        "FooterStyle",
        parent=styles["Normal"],
        alignment=1,
        fontSize=7.5,
        leading=10,
        fontName=font_oblique,
        textColor=colors.HexColor("#94a3b8"),
    )

    story: list[Any] = []

    # 1. Header
    header_data = [
        [
            Paragraph(f"<b>{company_name}</b>", header_title_style),
            Paragraph("INCOME TAX COMPUTATION", period_sub_style),
        ],
        [
            Paragraph(f"{company_address}<br/>{company_city_pin}".strip(), header_sub_style),
            Paragraph(
                f"<b>{period_title} &bull; FY {financial_year}</b><br/>{regime}", period_style
            ),
        ],
    ]
    header_table = Table(header_data, colWidths=[320, 203])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    story.append(header_table)
    story.append(Spacer(1, 10))
    story.append(HRFlowable(width="100%", thickness=0.75, color=colors.HexColor("#cbd5e1")))
    story.append(Spacer(1, 10))

    # 2. Employee Details
    emp_info_data = [
        [
            Paragraph("<b>Employee Name</b>", cell_label),
            Paragraph(f": {employee_name}", cell_label_bold),
            Paragraph(f"<b>{tax_id_label}</b>", cell_label),
            Paragraph(f": {pan}", cell_label_bold),
        ],
        [
            Paragraph("<b>Designation</b>", cell_label),
            Paragraph(f": {designation}", cell_label_bold),
            Paragraph("<b>Tax Regime</b>", cell_label),
            Paragraph(f": {regime}", cell_label_bold),
        ],
    ]
    emp_table = Table(emp_info_data, colWidths=[100, 160, 100, 163])
    emp_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ]
        )
    )
    story.append(emp_table)
    story.append(Spacer(1, 12))

    # 3. Gross Income & Exemption Breakdown
    story.append(Paragraph("<b>Gross Income & Exemption Breakdown</b>", section_title))
    story.append(Spacer(1, 4))
    gi_table_rows = []
    for label, val in gross_income_rows:
        gi_table_rows.append([Paragraph(label, cell_label), Paragraph(val, cell_num)])
    gi_table_rows.append(
        [
            Paragraph("<b>Net Taxable Income</b>", cell_label_bold),
            Paragraph(f"<b>{net_taxable_income}</b>", cell_num_bold),
        ]
    )
    gi_table = Table(gi_table_rows, colWidths=[383, 140])
    gi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -2), colors.HexColor("#f8fafc")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#eff6ff")),
                ("LINEBELOW", (0, -1), (-1, -1), 1, colors.HexColor("#93c5fd")),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.HexColor("#93c5fd")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#e2e8f0")),
            ]
        )
    )
    story.append(gi_table)
    story.append(Spacer(1, 12))

    # 4. Tax Liability Calculation
    story.append(Paragraph("<b>Tax Liability Calculation</b>", section_title))
    story.append(Spacer(1, 4))
    tax_rows = []
    for label, val in tax_liability_rows:
        tax_rows.append([Paragraph(label, cell_label), Paragraph(val, cell_num)])
    tax_rows.append(
        [
            Paragraph("<b>Total Annual Tax Payable</b>", cell_label_bold),
            Paragraph(f"<b>{total_tax_payable}</b>", cell_num_bold),
        ]
    )
    tax_rows.append(
        [
            Paragraph("<b>Monthly TDS Deduction</b>", cell_label_bold),
            Paragraph(f"<b>{monthly_tds}</b>", cell_num_bold),
        ]
    )
    tax_table = Table(tax_rows, colWidths=[383, 140])
    tax_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -3), colors.HexColor("#f8fafc")),
                ("BACKGROUND", (0, -2), (-1, -1), colors.HexColor("#fef2f2")),
                ("LINEABOVE", (0, -2), (-1, -2), 1, colors.HexColor("#fca5a5")),
                ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#e2e8f0")),
            ]
        )
    )
    story.append(tax_table)
    story.append(Spacer(1, 16))

    story.append(
        Paragraph(
            "— This is a system-generated official tax worksheet based on your payroll earnings and statutory tax slabs. —",
            footer_style,
        )
    )

    doc.build(story)
    return buf.getvalue()
