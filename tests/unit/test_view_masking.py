"""The view-level masking filter (package 20, O34). Pure functions, no database."""

import pytest

from app.core.view_masking import VISIBLE_TAIL, build_view_rows, is_sensitive_column, mask_value


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("pan", ""),
        ("pan_number", "Tax id"),
        ("panNumber", ""),
        ("employee_pan", ""),
        ("aadhaar", ""),
        ("aadhar_no", ""),
        ("bank_name", ""),
        ("ifsc", ""),
        ("iban", ""),
        ("swift_code", ""),
        ("account_number", ""),
        ("accountNumber", ""),
        ("account_no", ""),
        ("acct_no", ""),
        ("x", "PAN"),
        ("x", "Aadhaar number"),
        ("x", "Bank account"),
        ("x", "Account number"),
        ("x", "IFSC"),
    ],
)
def test_sensitive_columns_are_recognised_by_key_or_label(key: str, label: str):
    assert is_sensitive_column(key, label) is True


@pytest.mark.parametrize(
    ("key", "label"),
    [
        ("company", "Company"),
        ("span", "Time span"),
        ("account_manager", "Account manager"),
        ("number", "Number"),
        ("expansion", "Expansion"),
        ("first_name", "First name"),
        ("department", ""),
        ("panel", "Panel"),
    ],
)
def test_ordinary_columns_are_not_sensitive(key: str, label: str):
    assert is_sensitive_column(key, label) is False


def test_mask_keeps_only_the_last_four_readable_characters():
    assert VISIBLE_TAIL == 4
    assert mask_value("123456789012") == "********9012"
    assert mask_value("ABCDE1234F") == "******234F"
    assert mask_value("1234 5678 9012") == "**********9012"
    assert mask_value("  123456789012  ") == "********9012"


def test_mask_hides_a_short_value_completely():
    assert mask_value("12345") == "*2345"
    assert mask_value("1234") == "****"
    assert mask_value("12") == "**"
    assert mask_value("") == ""
    assert mask_value("   ") == ""


def test_an_already_masked_value_stays_masked():
    assert mask_value("XXXXXXXX9012") == "********9012"
    assert mask_value("••••••234F") == "******234F"
    assert mask_value("****9012") == "****9012"
    # Masking characters are never counted as readable; the tail the module showed is
    # the most that stays.
    assert mask_value("•••••12") == "*****12"
    assert mask_value("•••••") == "*****"


def test_build_rows_masks_only_sensitive_columns_and_keeps_order():
    header, body = build_view_rows(
        [("name", "Name"), ("pan", "PAN"), ("city", "City")],
        [["Asha", "ABCDE1234F", "Pune"]],
    )
    assert header == ["Name", "PAN", "City"]
    assert body == [["Asha", "******234F", "Pune"]]


def test_build_rows_cuts_and_pads_to_the_columns():
    _, body = build_view_rows([("a", "A"), ("b", "B")], [["1", "2", "3"], ["1"], []])
    assert body == [["1", "2"], ["1", ""], ["", ""]]


def test_build_rows_makes_cells_safe():
    header, body = build_view_rows([("a", "=A")], [["=1+1"], ["-2"], ["+3"], ["@x"], ["ok"]])
    assert header == ["'=A"]
    assert body == [["'=1+1"], ["'-2"], ["'+3"], ["'@x"], ["ok"]]


def test_a_masked_cell_cannot_start_a_formula():
    _, body = build_view_rows([("pan", "PAN")], [["=ABCDE1234F"]])
    assert body == [["*******234F"]]


def test_build_rows_masks_by_key_alone_and_by_label_alone():
    """A screen may name a sensitive column by its key ("pan") under a harmless label, or
    under a harmless key with a telling label ("Bank account"): both are masked."""
    _, body = build_view_rows(
        [("pan", "Tax id"), ("misc", "Bank account"), ("note", "Note")],
        [["ABCDE1234F", "123456789012", "123456789012"]],
    )
    assert body == [["******234F", "********9012", "123456789012"]]
