"""Support tickets (package 19, SETTINGS_SPEC S46–S52): the three pure rules.

Kept free of the database so each can be mutation-tested on its own:

- :func:`resolve_destination` — where a ticket goes: a company's own override when the
  super admin set one, else the platform default (S48, S49);
- :func:`render_support_template` — the super admin's message template with its named
  placeholders filled; a placeholder that does not resolve renders empty, never as the
  raw token (S50);
- :func:`redact_outbound` — strips secrets, tokens and personal identifiers from text
  before it leaves the product (A3). Enforced server-side on every outbound message.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from app.core.template_catalogue import render_text

#: The placeholders the template may use, with what each means (S50).
SUPPORT_PLACEHOLDERS: Mapping[str, str] = {
    "company": "The company's name",
    "actor": "Who raised the ticket (name and email)",
    "category": "The ticket's category",
    "subject": "The ticket's subject",
    "body": "What the person wrote",
    "ticket_id": "The ticket's number",
}

#: Ticket categories a company admin can choose.
SUPPORT_CATEGORIES: Mapping[str, str] = {
    "question": "A question",
    "problem": "Something is not working",
    "billing": "Billing and plan",
    "data": "Data, import or export",
    "feature": "A feature request",
    "other": "Something else",
}

#: Used until the super admin saves a template of their own.
DEFAULT_SUBJECT = "[{{ company }}] Support ticket {{ ticket_id }}: {{ subject }}"
DEFAULT_BODY = (
    "Company: {{ company }}\n"
    "Raised by: {{ actor }}\n"
    "Category: {{ category }}\n"
    "Ticket: {{ ticket_id }}\n\n"
    "{{ subject }}\n\n"
    "{{ body }}\n"
)

REDACTED = "[removed]"


@dataclass(frozen=True)
class Destination:
    """Where one ticket is sent. Never returned to a company admin."""

    email: str | None
    phone: str | None
    subject_template: str
    body_template: str
    #: "company" when a per-company override supplied the email, else "platform".
    source: str


@dataclass(frozen=True)
class DestinationRow:
    """The stored configuration, platform-wide or for one company. Empty fields mean
    "not set here"."""

    email: str | None = None
    phone: str | None = None
    subject_template: str | None = None
    body_template: str | None = None


def _clean(value: str | None) -> str | None:
    text = (value or "").strip()
    return text or None


def resolve_destination(
    platform: DestinationRow | None, company: DestinationRow | None
) -> Destination:
    """The destination for one company's ticket (S48, S49).

    A company override wins field by field over the platform default: a company on a
    different support plan may have its own mailbox while keeping the platform's
    template. A field neither sets falls back to the shipped default template, or to
    nothing for an address (the ticket is then kept and marked as not sent)."""
    base = platform or DestinationRow()
    own = company or DestinationRow()
    own_email = _clean(own.email)
    return Destination(
        email=own_email or _clean(base.email),
        phone=_clean(own.phone) or _clean(base.phone),
        subject_template=_clean(own.subject_template)
        or _clean(base.subject_template)
        or DEFAULT_SUBJECT,
        body_template=_clean(own.body_template) or _clean(base.body_template) or DEFAULT_BODY,
        source="company" if own_email else "platform",
    )


#: Any ``{{ … }}`` the merge engine's own pattern did not fill (a misspelt, upper-case or
#: punctuated name). Removed so no raw token ever reaches the message.
_LEFTOVER = re.compile(r"\{\{.*?\}\}", re.S)


def render_support_template(template: str, values: Mapping[str, str]) -> str:
    """``template`` with each known placeholder filled from ``values``. A placeholder
    that has no value, is not one of :data:`SUPPORT_PLACEHOLDERS`, or is not even a
    valid name renders as empty text (S50)."""
    known = {k: v for k, v in values.items() if k in SUPPORT_PLACEHOLDERS}
    return _LEFTOVER.sub("", render_text(template, known))


# -- outbound filter (A3) -------------------------------------------------------------

_PATTERNS: tuple[re.Pattern[str], ...] = (
    # JSON web tokens: three base64url parts.
    re.compile(r"\beyJ[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}\.[A-Za-z0-9_-]{5,}"),
    # "Bearer <token>" and "token: <value>", "password = <value>", "api key <value>".
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(
        r"(?i)\b(pass(?:word|wd|code)?|pwd|otp|secret|token|api[\s_-]?key|access[\s_-]?key)"
        r"\b\s*(?:[:=]|\bis\b)\s*\S+"
    ),
    # Provider-style keys: sk_live_..., ghp_..., AKIA....
    re.compile(r"\b(?:sk|pk|rk)_(?:live|test)_[A-Za-z0-9]{8,}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    # Long hex or base64 strings (hashes, keys, session ids).
    re.compile(r"\b[A-Fa-f0-9]{32,}\b"),
    re.compile(r"\b[A-Za-z0-9+/]{40,}={0,2}"),
    # Indian PAN: five letters, four digits, one letter.
    re.compile(r"\b[A-Za-z]{5}[0-9]{4}[A-Za-z]\b"),
    # IFSC code: four letters, 0, six letters or digits.
    re.compile(r"\b[A-Za-z]{4}0[A-Za-z0-9]{6}\b"),
    # Aadhaar (12 digits, optionally grouped 4-4-4), card numbers (13–19 digits) and bank
    # account numbers (9–18 digits), spaced or hyphenated or not.
    re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}(?:[ -]\d{1,7})?\b"),
    re.compile(r"\b\d{9,19}\b"),
    # Values already masked elsewhere in the product (••••34F, XXXXXX0101, ****1234).
    re.compile(r"[•*]{3,}\S*"),
    re.compile(r"\b[Xx]{4,}\d*\b"),
)


def redact_outbound(text: str) -> str:
    """``text`` with every secret, token, identifier or masked value replaced by
    ``[removed]``. Applied to every field of an outbound support message."""
    out = text or ""
    for pattern in _PATTERNS:
        out = pattern.sub(REDACTED, out)
    return out


def contains_sensitive(text: str) -> bool:
    """Whether :func:`redact_outbound` would change ``text``."""
    return redact_outbound(text) != (text or "")
