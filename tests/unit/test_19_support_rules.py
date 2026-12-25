"""Package 19: the three pure support rules (destination, placeholders, outbound filter).

No database: these are the functions mutation testing runs against.
"""

import pytest

from app.modules.platform.support_rules import (
    DEFAULT_BODY,
    DEFAULT_SUBJECT,
    REDACTED,
    SUPPORT_PLACEHOLDERS,
    DestinationRow,
    contains_sensitive,
    redact_outbound,
    render_support_template,
    resolve_destination,
)

# -- S48, S49: where a ticket goes ---------------------------------------------------


def test_platform_default_applies_when_the_company_has_no_override() -> None:
    d = resolve_destination(
        DestinationRow(
            email="desk@product.test", phone="+91 1", subject_template="S", body_template="B"
        ),
        None,
    )
    assert (d.email, d.phone, d.subject_template, d.body_template, d.source) == (
        "desk@product.test",
        "+91 1",
        "S",
        "B",
        "platform",
    )


def test_a_company_override_wins_over_the_platform_default() -> None:
    d = resolve_destination(
        DestinationRow(
            email="desk@product.test", phone="+91 1", subject_template="S", body_template="B"
        ),
        DestinationRow(
            email="vip@product.test", phone="+91 2", subject_template="VS", body_template="VB"
        ),
    )
    assert (d.email, d.phone, d.subject_template, d.body_template, d.source) == (
        "vip@product.test",
        "+91 2",
        "VS",
        "VB",
        "company",
    )


def test_an_override_fills_only_what_it_sets_the_rest_comes_from_the_platform() -> None:
    d = resolve_destination(
        DestinationRow(
            email="desk@product.test", phone="+91 1", subject_template="S", body_template="B"
        ),
        DestinationRow(email="vip@product.test"),
    )
    assert (d.email, d.phone, d.subject_template, d.body_template) == (
        "vip@product.test",
        "+91 1",
        "S",
        "B",
    )
    assert d.source == "company"


def test_an_override_without_an_email_keeps_the_platform_mailbox() -> None:
    d = resolve_destination(
        DestinationRow(email="desk@product.test"), DestinationRow(phone="+91 9", email="  ")
    )
    assert d.email == "desk@product.test"
    assert d.phone == "+91 9"
    assert d.source == "platform"


def test_nothing_configured_gives_no_address_and_the_shipped_template() -> None:
    d = resolve_destination(None, None)
    assert d.email is None
    assert d.phone is None
    assert d.subject_template == DEFAULT_SUBJECT
    assert d.body_template == DEFAULT_BODY
    assert d.source == "platform"


def test_blank_platform_values_count_as_not_set() -> None:
    d = resolve_destination(
        DestinationRow(email=" ", phone="", subject_template="  ", body_template="\n"), None
    )
    assert d.email is None
    assert d.phone is None
    assert d.subject_template == DEFAULT_SUBJECT
    assert d.body_template == DEFAULT_BODY


def test_addresses_are_trimmed() -> None:
    assert resolve_destination(DestinationRow(email="  desk@product.test "), None).email == (
        "desk@product.test"
    )


# -- S50: placeholders ---------------------------------------------------------------

VALUES = {
    "company": "Acme",
    "actor": "Asha",
    "category": "A question",
    "subject": "Help",
    "body": "Text",
    "ticket_id": "T-00001",
}


def test_every_named_placeholder_is_filled() -> None:
    template = " ".join("{{ " + k + " }}" for k in SUPPORT_PLACEHOLDERS)
    assert render_support_template(template, VALUES) == "Acme Asha A question Help Text T-00001"


@pytest.mark.parametrize(
    "token",
    [
        "{{ nope }}",  # an unknown name
        "{{ company.name }}",  # a dotted name the support template does not offer
        "{{ Company }}",  # upper case: not even a valid merge-field name
        "{{ ticket-id }}",  # punctuation
        "{{}}",  # empty
        "{{ subject",  # never closed — kept, it is not a placeholder
    ],
)
def test_an_unresolved_placeholder_renders_empty_never_as_the_raw_token(token: str) -> None:
    out = render_support_template(f"A {token} B", VALUES)
    if token.endswith("}}"):
        assert out == "A  B"
    else:
        assert out == f"A {token} B"
    assert "{{" not in out or not token.endswith("}}")


def test_a_known_placeholder_with_no_value_renders_empty() -> None:
    assert render_support_template("[{{ actor }}]", {"company": "Acme"}) == "[]"


def test_values_for_names_outside_the_list_are_ignored() -> None:
    assert render_support_template("{{ secret }}", {"secret": "x"}) == ""


def test_text_without_placeholders_is_unchanged() -> None:
    assert render_support_template("Plain text.", VALUES) == "Plain text."


# -- A3: nothing secret leaves the product ---------------------------------------------


@pytest.mark.parametrize(
    "secret",
    [
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.SflKxwRJSMeKKF2QT4fwpMeJf36POk6yJV_adQssw5c",
        "Bearer abc.def.ghi",
        "password: hunter2",
        "password=hunter2",
        "my password is hunter2",
        "PWD: Secret!9",
        "otp: 482913",
        "token = 9f8e7d",
        "api key: ZZZ-111",
        "api_key=ZZZ111",
        "secret: s3cr3t",
        "sk_live_51HabcdefGHIJKL",
        "ghp_abcdefghijklmnopqrstuvwxyz0123",
        "AKIAIOSFODNN7EXAMPLE",
        "d41d8cd98f00b204e9800998ecf8427e",
        "QUJDREVGR0hJSktMTU5PUFFSU1RVVldYWVphYmNkZWZnaGlq",
        "ABCDE1234F",
        "abcde1234f",
        "HDFC0001234",
        "1234 5678 9012",
        "1234-5678-9012",
        "123456789012",
        "4111 1111 1111 1111",
        "4111111111111111",
        "50100123456789",
        "•••••••34F",
        "XXXXXX0101",
        "****1234",
    ],
)
def test_secrets_tokens_and_identifiers_are_removed(secret: str) -> None:
    out = redact_outbound(f"Before {secret} after")
    assert REDACTED in out
    assert out.startswith("Before ")
    assert out.endswith(" after")
    # Nothing of a value longer than four characters survives whole.
    core = secret.split()[-1].split("=")[-1].split(":")[-1].strip()
    if len(core) > 4:
        assert core not in out
    assert contains_sensitive(f"Before {secret} after")


@pytest.mark.parametrize(
    "plain",
    [
        "I reset my password yesterday and the payslip still does not open.",
        "The token expired page shows twice.",
        "Payroll for March 2026 shows 31 days.",
        "Call me on extension 4021.",
        "Ticket T-00042 is about the bank transfer.",
    ],
)
def test_ordinary_text_is_left_alone(plain: str) -> None:
    assert redact_outbound(plain) == plain
    assert not contains_sensitive(plain)


def test_empty_text_stays_empty() -> None:
    assert redact_outbound("") == ""
    assert not contains_sensitive("")
