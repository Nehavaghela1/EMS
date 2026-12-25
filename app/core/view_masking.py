"""Masking for list views and their exports (package 20, O34).

A saved view chooses which columns a list shows; it never decides whether a sensitive
value is shown in full. Bank account numbers, IFSC codes, PAN and Aadhaar are masked
wherever a view's rows leave the server as a file, whatever the column is called on the
screen that asked. The API responses behind each list are already masked by their own
modules; this is the second, view-level layer, so no view or export can become a way
around it.
"""

import re

from app.core.csv_safety import csv_safe_cell

#: Words that mark a column as sensitive, matched against the column's key and its
#: on-screen label, split into lower-case words. Any one is enough.
SENSITIVE_WORDS = frozenset({"pan", "aadhaar", "aadhar", "bank", "ifsc", "iban", "swift"})
#: Word pairs that mark a column as sensitive only together ("account number").
SENSITIVE_PAIRS = (
    frozenset({"account", "number"}),
    frozenset({"account", "no"}),
    frozenset({"acct", "no"}),
)
#: How many trailing characters of a sensitive value stay readable.
VISIBLE_TAIL = 4
MASK_CHAR = "*"

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    # camelCase and snake_case both split: "panNumber" -> {"pan", "number"}.
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return set(_WORD.findall(spaced.lower()))


def sensitive_kind(key: str, label: str = "") -> str | None:
    """Which kind of sensitive data a column holds, "pan", "aadhaar" or "bank", from its
    key or its label; None for an ordinary column. PAN and Aadhaar win over bank words,
    so each company masking setting (package 23, box 20) reaches its own columns."""
    words = _words(key) | _words(label)
    if "pan" in words:
        return "pan"
    if words & {"aadhaar", "aadhar"}:
        return "aadhaar"
    if words & SENSITIVE_WORDS or any(pair <= words for pair in SENSITIVE_PAIRS):
        return "bank"
    return None


def is_sensitive_column(key: str, label: str = "") -> bool:
    """Whether a column holds bank, PAN or Aadhaar data, from its key or its label."""
    return sensitive_kind(key, label) is not None


def mask_value(value: str, visible: int = VISIBLE_TAIL) -> str:
    """Hide all but the last ``visible`` letters and digits of a value. ``visible`` is
    the company's choice (box 20) and can only lower the product's ``VISIBLE_TAIL``:
    a larger number is read as ``VISIBLE_TAIL``, so no setting can show more.

    A value already masked by its module stays masked: its masking characters are not
    letters or digits, so they are never counted as readable, and the tail it showed is
    the most it keeps. A short raw value is hidden completely, so a four-digit value is
    never shown in full.
    """
    visible = max(0, min(visible, VISIBLE_TAIL))
    text = value.strip()
    if text == "":
        return ""
    readable = [c for c in text if c.isalnum()]
    pre_masked = any(not (c.isalnum() or c.isspace()) for c in text)
    if visible == 0 or not readable or (len(readable) <= VISIBLE_TAIL and not pre_masked):
        return MASK_CHAR * len(text)
    tail = "".join(readable[-visible:])
    return MASK_CHAR * (len(text) - len(tail)) + tail


def build_view_rows(
    columns: list[tuple[str, str]],
    rows: list[list[str]],
    visible: dict[str, int] | None = None,
) -> tuple[list[str], list[list[str]]]:
    """The header and body of a view export: one cell per chosen column, in the view's
    order; sensitive columns masked; every cell made safe for a spreadsheet.
    ``visible`` maps a kind ("bank", "pan", "aadhaar") to the company's tail length;
    a kind not in it keeps the product's ``VISIBLE_TAIL``.

    A row with more or fewer cells than there are columns is cut or padded to the
    columns, so a file never carries a column the view did not choose."""
    kinds = [sensitive_kind(key, label) for key, label in columns]
    tails = visible or {}
    header = [csv_safe_cell(label) for _, label in columns]
    body: list[list[str]] = []
    width = len(columns)
    for row in rows:
        cells = list(row[:width]) + [""] * max(0, width - len(row))
        body.append(
            [
                csv_safe_cell(
                    mask_value(cell, tails.get(kind, VISIBLE_TAIL)) if (kind := kinds[i]) else cell
                )
                for i, cell in enumerate(cells)
            ]
        )
    return header, body
