# ruff: noqa: E501
"""Draws payroll documents (payslips, final settlement statements and payroll letters)
from a company's template options (``app/core/document_layouts.py``).

Every caller hands in already formatted text (money in the company's currency, dates in
its date format); this module only lays it out. Every piece of text is XML-escaped
before it reaches ReportLab's mini-markup, so a name such as "R&D <Ops>" prints as
written and can never inject markup. Pictures (logo, signature) are decoded and checked
by Pillow and drawn only when they are a real PNG, JPEG or WebP image of sane size;
anything else is silently left out, never fetched from a URL.
"""

from __future__ import annotations

import base64
import binascii
import io
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape

from PIL import Image as PILImage
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Flowable,
    HRFlowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.modules.payroll.pdf_export import _ensure_unicode_fonts

PAGE_WIDTH = A4[0]
MARGIN = 36
CONTENT_WIDTH = PAGE_WIDTH - 2 * MARGIN  # 523 points

#: A picture larger than this many pixels is refused (decompression bombs).
_MAX_IMAGE_PIXELS = 25_000_000
_ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP"}

INK = colors.HexColor("#0f172a")
MUTED = colors.HexColor("#64748b")
LINE = colors.HexColor("#e2e8f0")
SOFT = colors.HexColor("#f8fafc")


@dataclass(frozen=True)
class Line:
    """One row of an earnings, deductions or contributions table."""

    name: str
    amount: str
    ytd: str | None = None


@dataclass
class PayslipDoc:
    company_name: str
    address_lines: list[str]
    title: str  # e.g. "Payslip for the month of December 2026"
    details: list[tuple[str, str]]
    net_pay: str
    net_label: str
    days_line: str | None
    earnings: list[Line]
    deductions: list[Line]
    gross_total: str
    deductions_total: str
    gross_ytd: str | None = None
    deductions_ytd: str | None = None
    employer_contributions: list[Line] = field(default_factory=list)
    reimbursements: str | None = None
    net_words: str | None = None
    net_formula: str = "Gross Earnings - Total Deductions"
    #: Extra rows printed under the earnings/deductions (final settlement items).
    summary_rows: list[tuple[str, str]] = field(default_factory=list)


@dataclass
class BreakupRow:
    name: str
    monthly: str
    annual: str


@dataclass
class LetterDoc:
    company_name: str
    address_lines: list[str]
    title: str
    date_text: str
    intro: str
    closing: str
    #: Salary break-up letters.
    earnings: list[BreakupRow] = field(default_factory=list)
    total: BreakupRow | None = None
    #: Bonus letters: (label, value) rows.
    facts: list[tuple[str, str]] = field(default_factory=list)
    default_signer_name: str = ""
    default_signer_title: str = ""


# --- pictures --------------------------------------------------------------------------


def decode_image(data_url: str | None) -> bytes | None:
    """The bytes of a base64 PNG/JPEG/WebP data URL when Pillow confirms it is a real
    image of sane size; otherwise None. Never fetches anything."""
    if not data_url or not isinstance(data_url, str):
        return None
    s = data_url.strip()
    if not s.lower().startswith("data:image/") or ";base64," not in s:
        return None
    try:
        raw = base64.b64decode(s.split(";base64,", 1)[1], validate=False)
    except (binascii.Error, ValueError):
        return None
    try:
        with PILImage.open(io.BytesIO(raw)) as img:
            if img.format not in _ALLOWED_IMAGE_FORMATS:
                return None
            if img.width * img.height > _MAX_IMAGE_PIXELS:
                return None
            img.verify()
    except Exception:
        return None
    return raw


def _image(raw: bytes | None, max_height: float, max_width: float) -> Flowable | None:
    if not raw:
        return None
    try:
        with PILImage.open(io.BytesIO(raw)) as opened:
            opened.load()
            img: PILImage.Image = opened
            if img.mode not in ("RGB", "RGBA", "L", "LA"):
                img = img.convert("RGBA")
            width, height = img.size
            buf = io.BytesIO()
            img.save(buf, format="PNG")
    except Exception:
        return None
    if width <= 0 or height <= 0:
        return None
    scale = min(max_height / height, max_width / width)
    flow = Image(
        ImageReader(io.BytesIO(buf.getvalue())), width=width * scale, height=height * scale
    )
    flow.hAlign = "RIGHT"
    return flow


# --- text helpers ----------------------------------------------------------------------


def _t(value: Any) -> str:
    """Escape one value for a Paragraph."""
    return escape("" if value is None else str(value))


def _multiline(text: str) -> str:
    return "<br/>".join(_t(part) for part in (text or "").split("\n"))


def _colour(value: Any, fallback: str = "#2563eb") -> colors.Color:
    try:
        return colors.HexColor(str(value))
    except Exception:
        return colors.HexColor(fallback)


def _tint(colour: colors.Color, amount: float) -> colors.Color:
    """``colour`` mixed with white; amount 0..1 is how much white."""
    return colors.Color(
        colour.red + (1 - colour.red) * amount,
        colour.green + (1 - colour.green) * amount,
        colour.blue + (1 - colour.blue) * amount,
    )


class _Styles:
    def __init__(self) -> None:
        self.reg, self.bold, self.italic = _ensure_unicode_fonts()

    def p(
        self,
        name: str,
        size: float = 8.5,
        *,
        bold: bool = False,
        colour: colors.Color = INK,
        align: int = 0,
        leading: float | None = None,
        italic: bool = False,
    ) -> ParagraphStyle:
        return ParagraphStyle(
            name,
            fontName=self.italic if italic else (self.bold if bold else self.reg),
            fontSize=size,
            leading=leading or size * 1.35,
            textColor=colour,
            alignment=align,
        )


def _plain_table(
    rows: list[list[Any]], widths: Sequence[float], extra: list[Any] | None = None
) -> Table:
    table = Table(rows, colWidths=list(widths))
    table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                *(extra or []),
            ]
        )
    )
    return table


def _letterhead(
    st: _Styles,
    company_name: str,
    address_lines: list[str],
    options: Mapping[str, Any],
    logo: bytes | None,
    *,
    on_band: bool = False,
) -> Table:
    colour = colors.white if on_band else INK
    sub = colors.HexColor("#e2e8f0") if on_band else MUTED
    left: list[Any] = [
        Paragraph(f"<b>{_t(company_name)}</b>", st.p("co", 15, bold=True, colour=colour))
    ]
    if options.get("show_address", True) and any(address_lines):
        left.append(Spacer(1, 3))
        left.append(
            Paragraph(
                _multiline("\n".join(a for a in address_lines if a)), st.p("addr", 8.5, colour=sub)
            )
        )
    right: Any = ""
    if options.get("show_logo", True):
        size = float(options.get("logo_size") or 56)
        right = _image(logo, size, 200) or ""
    return _plain_table(
        [[left, right]], [CONTENT_WIDTH - 200, 200], [("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    )


def _signature_block(
    st: _Styles, options: Mapping[str, Any], default_name: str = "", default_title: str = ""
) -> list[Any]:
    if not options.get("show_signature"):
        return []
    out: list[Any] = [Spacer(1, 18)]
    salutation = options.get("closing_salutation") or ""
    if salutation:
        out.append(Paragraph(_t(salutation), st.p("sal", 9)))
        out.append(Spacer(1, 4))
    sig = _image(decode_image(options.get("signature_image")), 42, 160)
    if sig is not None:
        sig.hAlign = "LEFT"
        out.append(sig)
    else:
        out.append(Spacer(1, 26))
    name = options.get("signer_name") or default_name
    title = options.get("signer_title") or default_title
    if name:
        out.append(Paragraph(f"<b>{_t(name)}</b>", st.p("sn", 9, bold=True)))
    if title:
        out.append(Paragraph(_t(title), st.p("stl", 8.5, colour=MUTED)))
    return [KeepTogether(out)]


def _footer(st: _Styles, options: Mapping[str, Any]) -> list[Any]:
    out: list[Any] = [Spacer(1, 18)]
    text = options.get("footer_text") or ""
    if text:
        out.append(Paragraph(_multiline(text), st.p("ft", 8, colour=MUTED, align=1)))
        out.append(Spacer(1, 4))
    out.append(
        Paragraph(
            "— This is a system-generated document. —",
            st.p("sys", 7.5, colour=colors.HexColor("#94a3b8"), align=1, italic=True),
        )
    )
    return out


def _build(story: list[Any]) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
    )
    doc.build(story)
    return buf.getvalue()


# --- payslips --------------------------------------------------------------------------


def _amount_table(
    st: _Styles,
    heading: str,
    lines: list[Line],
    total_label: str,
    total: str,
    total_ytd: str | None,
    width: float,
    show_ytd: bool,
    accent: colors.Color,
    *,
    mono: bool,
    pad_to: int = 0,
    size: float = 8.5,
    boxed: bool = True,
    heading_colour: colors.Color | None = None,
) -> Table:
    num_head = st.p("nh", size - 0.5, bold=True, colour=MUTED, align=2)
    cells = st.p("c", size)
    nums = st.p("n", size, align=2)
    head = [
        Paragraph(
            _t(heading).upper(), st.p("h", size - 0.5, bold=True, colour=heading_colour or MUTED)
        ),
        Paragraph("AMOUNT", num_head),
    ]
    if show_ytd:
        head.append(Paragraph("YTD", num_head))
    rows: list[list[Any]] = [head]
    for line in lines:
        row = [Paragraph(_t(line.name), cells), Paragraph(_t(line.amount), nums)]
        if show_ytd:
            row.append(Paragraph(_t(line.ytd or ""), nums))
        rows.append(row)
    while len(rows) < pad_to + 1:
        rows.append(["", ""] + ([""] if show_ytd else []))
    tot = [
        Paragraph(f"<b>{_t(total_label)}</b>", st.p("tl", size, bold=True)),
        Paragraph(f"<b>{_t(total)}</b>", st.p("tv", size, bold=True, align=2)),
    ]
    if show_ytd:
        tot.append(Paragraph(f"<b>{_t(total_ytd or '')}</b>", st.p("ty", size, bold=True, align=2)))
    rows.append(tot)
    if show_ytd:
        widths = [width - 150, 75, 75]
    else:
        widths = [width - 90, 90]
    head_bg = SOFT if mono else _tint(accent, 0.9)
    pad = 4 if size >= 8.5 else 2
    style: list[Any] = [
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, LINE),
        ("LINEABOVE", (0, -1), (-1, -1), 0.75, LINE),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), pad),
        ("BOTTOMPADDING", (0, 0), (-1, -1), pad),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    if boxed:
        style += [("BACKGROUND", (0, 0), (-1, 0), head_bg), ("BOX", (0, 0), (-1, -1), 0.75, LINE)]
    table = Table(rows, colWidths=widths)
    table.setStyle(TableStyle(style))
    return table


def _spreadsheet_table(st: _Styles, doc: PayslipDoc, show_ytd: bool, accent: colors.Color) -> Table:
    """Earnings and deductions in one ruled grid, like a ledger sheet."""
    head_style = st.p("sh", 7.5, bold=True, colour=INK)
    num_head = st.p("snh", 7.5, bold=True, colour=INK, align=2)
    cell = st.p("sc", 8)
    num = st.p("sn", 8, align=2)
    side = ["AMOUNT"] + (["YTD"] if show_ytd else [])
    head: list[Any] = [Paragraph("EARNINGS", head_style)]
    head += [Paragraph(h, num_head) for h in side]
    head.append(Paragraph("DEDUCTIONS", head_style))
    head += [Paragraph(h, num_head) for h in side]
    rows: list[list[Any]] = [head]

    def cells(line: Line | None) -> list[Any]:
        if line is None:
            return ["" for _ in range(1 + len(side))]
        out: list[Any] = [Paragraph(_t(line.name), cell), Paragraph(_t(line.amount), num)]
        if show_ytd:
            out.append(Paragraph(_t(line.ytd or ""), num))
        return out

    for i in range(max(len(doc.earnings), len(doc.deductions))):
        e = doc.earnings[i] if i < len(doc.earnings) else None
        d = doc.deductions[i] if i < len(doc.deductions) else None
        rows.append(cells(e) + cells(d))
    total_row: list[Any] = [
        Paragraph("<b>Gross Earnings</b>", st.p("sgl", 8, bold=True)),
        Paragraph(f"<b>{_t(doc.gross_total)}</b>", st.p("sgv", 8, bold=True, align=2)),
    ]
    if show_ytd:
        total_row.append(Paragraph(_t(doc.gross_ytd or ""), num))
    total_row += [
        Paragraph("<b>Total Deductions</b>", st.p("sdl", 8, bold=True)),
        Paragraph(f"<b>{_t(doc.deductions_total)}</b>", st.p("sdv", 8, bold=True, align=2)),
    ]
    if show_ytd:
        total_row.append(Paragraph(_t(doc.deductions_ytd or ""), num))
    rows.append(total_row)
    half = CONTENT_WIDTH / 2
    widths = [half - 150, 75, 75] * 2 if show_ytd else [half - 90, 90] * 2
    table = Table(rows, colWidths=widths)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("BACKGROUND", (0, 0), (-1, 0), _tint(accent, 0.85)),
                ("BACKGROUND", (0, -1), (-1, -1), SOFT),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return table


def _details_grid(
    st: _Styles, details: list[tuple[str, str]], width: float, columns: int, size: float = 8.5
) -> Table | None:
    if not details:
        return None
    label = st.p("dl", size - 0.5, colour=MUTED)
    value = st.p("dv", size, bold=True)
    per_col = (len(details) + columns - 1) // columns
    cols = [details[i * per_col : (i + 1) * per_col] for i in range(columns)]
    rows: list[list[Any]] = []
    for r in range(per_col):
        row: list[Any] = []
        for c in range(columns):
            if r < len(cols[c]):
                lab, val = cols[c][r]
                row += [Paragraph(_t(lab), label), Paragraph(_t(val), value)]
            else:
                row += ["", ""]
        rows.append(row)
    col_w = width / columns
    widths: list[float] = []
    for _ in range(columns):
        widths += [col_w * 0.42, col_w * 0.58]
    return _plain_table(
        rows,
        widths,
        [("BOTTOMPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 6)],
    )


def _net_box(st: _Styles, doc: PayslipDoc, accent: colors.Color, mono: bool) -> Table:
    green = INK if mono else colors.HexColor("#15803d")
    rows = [
        [Paragraph(_t(doc.net_label), st.p("nl", 8, colour=MUTED, align=1))],
        [
            Paragraph(
                f"<b>{_t(doc.net_pay)}</b>",
                st.p("nv", 17, bold=True, colour=green, align=1, leading=21),
            )
        ],
    ]
    if doc.days_line:
        rows.append([Paragraph(_t(doc.days_line), st.p("nd", 7.5, colour=MUTED, align=1))])
    box = Table(rows, colWidths=[170])
    box.setStyle(
        TableStyle(
            [
                ("BOX", (0, 0), (-1, -1), 0.9, LINE if mono else _tint(accent, 0.6)),
                ("BACKGROUND", (0, 0), (-1, -1), colors.white if mono else _tint(accent, 0.95)),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    return box


def _net_banner(
    st: _Styles, doc: PayslipDoc, options: Mapping[str, Any], accent: colors.Color, mono: bool
) -> list[Any]:
    left = Paragraph(
        f"<b>Total Net Payable</b> &nbsp;<font size='7.5' color='#64748b'>({_t(doc.net_formula)})</font>",
        st.p("bl", 9.5, bold=True),
    )
    right = Paragraph(f"<b>{_t(doc.net_pay)}</b>", st.p("bv", 13, bold=True, align=2, leading=16))
    banner = Table([[left, right]], colWidths=[CONTENT_WIDTH - 170, 170])
    banner.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), SOFT if mono else _tint(accent, 0.92)),
                ("LINEBEFORE", (0, 0), (0, 0), 3, INK if mono else accent),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
                ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    out: list[Any] = [banner]
    if options.get("show_net_in_words", True) and doc.net_words:
        out.append(Spacer(1, 5))
        out.append(
            Paragraph(
                f"<b>Amount in words:</b> {_t(doc.net_words)}",
                st.p("w", 8, colour=colors.HexColor("#475569")),
            )
        )
    return out


def render_payslip(
    doc: PayslipDoc, layout: str, options: Mapping[str, Any], logo: bytes | None
) -> bytes:
    """A payslip (or final settlement statement) in ``layout``. Seven layouts:

    - standard: details beside a net pay box, earnings and deductions side by side;
    - elegant: a tinted title strip, open (unboxed) tables, a soft net pay box;
    - professional: a coloured header band, details in two columns;
    - simple: one column in black and white;
    - mini: compact, small type, details in three columns, fits half a page;
    - lite: details beside the net pay, earnings then deductions with accent headings;
    - spreadsheet: one ruled grid for earnings and deductions, like a ledger sheet.

    Package 19 (S56): the template chooses which blocks are drawn and their order
    (``ordered_blocks``) and the body type size (``font_size``; mini draws a point
    smaller). Earnings and deductions next to each other in the order sit side by side
    where the layout does that; apart, each takes the full width.

    An unknown layout draws as standard."""
    from app.core.document_layouts import ordered_blocks

    st = _Styles()
    accent = _colour(options.get("accent_color"))
    if layout not in (
        "standard",
        "elegant",
        "professional",
        "simple",
        "mini",
        "lite",
        "spreadsheet",
    ):
        layout = "standard"
    mono = layout == "simple"
    try:
        base = float(options.get("font_size") or 8.5)
    except (TypeError, ValueError):
        base = 8.5
    size = base - 1 if layout == "mini" else base
    gap = 6 if layout == "mini" else 10
    show_ytd = bool(options.get("show_ytd")) and any(
        line.ytd for line in doc.earnings + doc.deductions
    )

    def amounts(
        heading: str,
        lines: list[Line],
        label: str,
        total: str,
        ytd: str | None,
        width: float,
        pad_to: int = 0,
    ) -> Table:
        return _amount_table(
            st,
            heading,
            lines,
            label,
            total,
            ytd,
            width,
            show_ytd,
            accent,
            mono=mono,
            pad_to=pad_to,
            size=size,
            boxed=layout not in ("elegant", "lite"),
            heading_colour=accent if layout in ("lite", "elegant") else None,
        )

    earnings_args = ("Earnings", doc.earnings, "Gross Earnings", doc.gross_total, doc.gross_ytd)
    deductions_args = (
        "Deductions",
        doc.deductions,
        "Total Deductions",
        doc.deductions_total,
        doc.deductions_ytd,
    )

    def header() -> list[Any]:
        out: list[Any] = []
        if layout == "professional":
            head = _letterhead(st, doc.company_name, doc.address_lines, options, logo, on_band=True)
            band = Table([[head]], colWidths=[CONTENT_WIDTH])
            band.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), accent),
                        ("LEFTPADDING", (0, 0), (-1, -1), 14),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
                        ("TOPPADDING", (0, 0), (-1, -1), 12),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
                    ]
                )
            )
            out.append(band)
        else:
            out.append(_letterhead(st, doc.company_name, doc.address_lines, options, logo))
            out.append(Spacer(1, 6 if layout == "mini" else 8))
            rule = INK if mono else (accent if layout in ("lite", "spreadsheet") else LINE)
            out.append(HRFlowable(width="100%", thickness=0.8, color=rule))
        out.append(Spacer(1, gap))
        title = Paragraph(f"<b>{_t(doc.title)}</b>", st.p("title", size + 3, bold=True))
        if layout == "elegant":
            strip = Table([[title]], colWidths=[CONTENT_WIDTH])
            strip.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, -1), _tint(accent, 0.93)),
                        ("LINEBEFORE", (0, 0), (0, 0), 3, accent),
                        ("TOPPADDING", (0, 0), (-1, -1), 6),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                        ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ]
                )
            )
            out.append(strip)
        else:
            out.append(title)
        return out

    def details() -> list[Any]:
        out: list[Any] = []
        if layout in ("simple", "mini"):
            grid = _details_grid(st, doc.details, CONTENT_WIDTH, 3 if layout == "mini" else 2, size)
            if grid is not None:
                out.append(grid)
            if doc.days_line:
                out.append(Spacer(1, 3))
                out.append(Paragraph(_t(doc.days_line), st.p("sd", size - 0.5, colour=MUTED)))
            return out
        columns = 2 if layout in ("professional", "lite", "spreadsheet") else 1
        grid = _details_grid(st, doc.details, CONTENT_WIDTH - 185, columns, size)
        out.append(
            _plain_table(
                [[grid or "", _net_box(st, doc, accent, mono)]], [CONTENT_WIDTH - 175, 175]
            )
        )
        return out

    def money_tables(with_earnings: bool, with_deductions: bool) -> list[Any]:
        if layout == "spreadsheet":
            shown = PayslipDoc(
                **{
                    **doc.__dict__,
                    "earnings": doc.earnings if with_earnings else [],
                    "deductions": doc.deductions if with_deductions else [],
                }
            )
            return [_spreadsheet_table(st, shown, show_ytd, accent)]
        side_by_side = layout not in ("simple", "lite")
        if with_earnings and with_deductions and side_by_side:
            half = (CONTENT_WIDTH - 10) / 2
            pad = max(len(doc.earnings), len(doc.deductions))
            return [
                _plain_table(
                    [
                        [
                            amounts(*earnings_args, half, pad),
                            "",
                            amounts(*deductions_args, half, pad),
                        ]
                    ],
                    [half, 10, half],
                )
            ]
        out: list[Any] = []
        if with_earnings:
            out.append(amounts(*earnings_args, CONTENT_WIDTH))
        if with_deductions:
            if out:
                out.append(Spacer(1, 8))
            out.append(amounts(*deductions_args, CONTENT_WIDTH))
        return out

    def net_pay() -> list[Any]:
        out: list[Any] = []
        if doc.summary_rows:
            rows = [
                [Paragraph(_t(k), st.p("sk", size)), Paragraph(_t(v), st.p("sv", size, align=2))]
                for k, v in doc.summary_rows
            ]
            table = Table(rows, colWidths=[CONTENT_WIDTH - 140, 140])
            table.setStyle(
                TableStyle(
                    [
                        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            out += [table, Spacer(1, 8)]
        if options.get("show_reimbursements", True) and doc.reimbursements:
            out.append(
                Paragraph(
                    f"Reimbursements paid with this salary: <b>{_t(doc.reimbursements)}</b>",
                    st.p("r", size),
                )
            )
            out.append(Spacer(1, 8))
        out.extend(_net_banner(st, doc, options, accent, mono))
        if options.get("show_employer_contributions") and doc.employer_contributions:
            out.append(Spacer(1, 12))
            out.append(
                Paragraph(
                    "<b>Benefits paid by the employer</b> (not deducted from your pay)",
                    st.p("bh", size, bold=True),
                )
            )
            out.append(Spacer(1, 4))
            rows = [
                [
                    Paragraph(_t(c.name), st.p("bc", size)),
                    Paragraph(_t(c.amount), st.p("ba", size, align=2)),
                ]
                for c in doc.employer_contributions
            ]
            table = Table(rows, colWidths=[CONTENT_WIDTH - 140, 140])
            table.setStyle(
                TableStyle(
                    [
                        ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            out.append(table)
        return out

    order = ordered_blocks(options)
    story: list[Any] = []
    i = 0
    while i < len(order):
        block = order[i]
        part: list[Any]
        if block in ("earnings", "deductions"):
            pair = i + 1 < len(order) and {block, order[i + 1]} == {"earnings", "deductions"}
            part = money_tables(block == "earnings" or pair, block == "deductions" or pair)
            i += 2 if pair else 1
        else:
            part = {
                "header": header,
                "details": details,
                "net_pay": net_pay,
                "signature": lambda: _signature_block(st, options),
                "footer": lambda: _footer(st, options),
            }[block]()
            i += 1
        if part:
            if story and block not in ("signature", "footer"):
                story.append(Spacer(1, gap))
            story.extend(part)
    return _build(story)


# --- letters ---------------------------------------------------------------------------


def render_letter(
    doc: LetterDoc, layout: str, options: Mapping[str, Any], logo: bytes | None
) -> bytes:
    """A payroll letter (salary certificate, revision or bonus letter) in ``layout``:
    standard or modern."""
    st = _Styles()
    accent = _colour(options.get("accent_color"))
    modern = layout == "modern"
    story: list[Any] = [
        _letterhead(st, doc.company_name, doc.address_lines, options, logo),
        Spacer(1, 8),
    ]
    story.append(
        HRFlowable(width="100%", thickness=2 if modern else 0.8, color=accent if modern else LINE)
    )
    story.append(Spacer(1, 14))
    story.append(
        Paragraph(
            f"<b>{_t(doc.title)}</b>",
            st.p("lt", 13, bold=True, align=1, colour=accent if modern else INK),
        )
    )
    story.append(Spacer(1, 10))
    story.append(Paragraph(f"Date: {_t(doc.date_text)}", st.p("ld", 9, align=2)))
    story.append(Spacer(1, 8))
    body = st.p("lb", 9.5, leading=14)
    for para in [p for p in doc.intro.split("\n\n") if p.strip()]:
        story.append(Paragraph(_multiline(para.strip()), body))
        story.append(Spacer(1, 7))

    if doc.earnings:
        show_annual = bool(options.get("show_annual_column", True))
        header = [
            Paragraph("<b>Earnings</b>", st.p("eh", 8.5, bold=True)),
            Paragraph("<b>Monthly</b>", st.p("em", 8.5, bold=True, align=2)),
        ]
        if show_annual:
            header.append(Paragraph("<b>Annual</b>", st.p("ea", 8.5, bold=True, align=2)))
        rows: list[list[Any]] = [header]

        def _row(r: BreakupRow, bold: bool = False) -> list[Any]:
            wrap = (lambda s: f"<b>{s}</b>") if bold else (lambda s: s)
            out = [
                Paragraph(wrap(_t(r.name)), st.p("bn", 8.5, bold=bold)),
                Paragraph(wrap(_t(r.monthly)), st.p("bm", 8.5, bold=bold, align=2)),
            ]
            if show_annual:
                out.append(Paragraph(wrap(_t(r.annual)), st.p("bq", 8.5, bold=bold, align=2)))
            return out

        rows += [_row(r) for r in doc.earnings]
        if doc.total is not None:
            rows.append(_row(doc.total, bold=True))
        widths = [CONTENT_WIDTH - 220, 110, 110] if show_annual else [CONTENT_WIDTH - 140, 140]
        table = Table(rows, colWidths=widths)
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), _tint(accent, 0.9) if modern else SOFT),
            ("LINEBELOW", (0, 0), (-1, -1), 0.5, LINE),
            ("BOX", (0, 0), (-1, -1), 0.75, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ]
        if doc.total is not None:
            style.append(("BACKGROUND", (0, -1), (-1, -1), SOFT))
        table.setStyle(TableStyle(style))
        story.append(Spacer(1, 4))
        story.append(table)
        story.append(Spacer(1, 10))

    if doc.facts:
        rows = [
            [
                Paragraph(_t(k), st.p("fk", 9, colour=MUTED)),
                Paragraph(f"<b>{_t(v)}</b>", st.p("fv", 9, bold=True)),
            ]
            for k, v in doc.facts
        ]
        table = Table(rows, colWidths=[150, CONTENT_WIDTH - 150])
        table.setStyle(
            TableStyle(
                [
                    ("BOX", (0, 0), (-1, -1), 0.75, LINE),
                    ("BACKGROUND", (0, 0), (-1, -1), _tint(accent, 0.95) if modern else SOFT),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ]
            )
        )
        story.append(Spacer(1, 4))
        story.append(table)
        story.append(Spacer(1, 10))

    for para in [p for p in doc.closing.split("\n\n") if p.strip()]:
        story.append(Paragraph(_multiline(para.strip()), body))
        story.append(Spacer(1, 7))

    story.extend(_signature_block(st, options, doc.default_signer_name, doc.default_signer_title))
    story.extend(_footer(st, options))
    return _build(story)
