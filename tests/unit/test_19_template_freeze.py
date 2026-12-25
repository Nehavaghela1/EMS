"""Package 19 (S58): which template a reissued payslip uses. Pure; the mutation target."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.core.document_layouts import (
    DOCUMENT_KINDS,
    layout_keys,
)
from app.modules.payroll.template_freeze import (
    SNAPSHOT_KEYS,
    is_usable,
    layout_and_options,
    public_view,
    snapshot,
)

LAYOUTS = layout_keys(DOCUMENT_KINDS["payslip"])
WHEN = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
CURRENT = ("standard", {"footer_text": "today"})


def _record(**over):
    rec = snapshot(
        name="Head office",
        version=3,
        layout="simple",
        options={"footer_text": "issued", "show_ytd": False},
        issued_at=WHEN,
    )
    rec.update(over)
    return rec


# --- snapshot ----------------------------------------------------------------------------


def test_snapshot_holds_every_key_and_copies_the_options() -> None:
    options = {"footer_text": "issued"}
    rec = snapshot(name="A", version=2, layout="mini", options=options, issued_at=WHEN)
    assert tuple(rec) == SNAPSHOT_KEYS
    assert rec == {
        "name": "A",
        "version": 2,
        "layout": "mini",
        "options": {"footer_text": "issued"},
        "issued_at": "2026-12-01T09:30:00+00:00",
    }
    options["footer_text"] = "changed later"
    assert rec["options"]["footer_text"] == "issued", "a later change reached the record"


def test_snapshot_version_is_a_whole_number() -> None:
    rec = snapshot(name="A", version="4", layout="mini", options={}, issued_at=WHEN)  # type: ignore[arg-type]
    assert rec["version"] == 4


# --- which template a reissued payslip uses ------------------------------------------------


def test_a_usable_record_wins_over_the_current_template() -> None:
    layout, options = layout_and_options(_record(), LAYOUTS, {"footer_text": "", "x": 1}, CURRENT)
    assert layout == "simple"
    assert options == {"footer_text": "issued", "show_ytd": False, "x": 1}


def test_an_option_added_after_issue_takes_its_default_but_never_overrides() -> None:
    _, options = layout_and_options(
        _record(), LAYOUTS, {"footer_text": "default", "new_option": "d"}, CURRENT
    )
    assert options["footer_text"] == "issued"
    assert options["new_option"] == "d"


@pytest.mark.parametrize(
    "record",
    [
        None,
        "not a record",
        [],
        {},
        {k: v for k, v in _record().items() if k != "options"},
        {k: v for k, v in _record().items() if k != "issued_at"},
        {k: v for k, v in _record().items() if k != "name"},
        {k: v for k, v in _record().items() if k != "version"},
        {k: v for k, v in _record().items() if k != "layout"},
        _record(options="footer"),
        _record(options=None),
        _record(layout="retired_layout"),
    ],
)
def test_without_a_usable_record_the_current_template_is_used(record) -> None:
    assert not is_usable(record, LAYOUTS)
    layout, options = layout_and_options(record, LAYOUTS, {"footer_text": "d"}, CURRENT)
    assert (layout, options) == CURRENT
    options["footer_text"] = "mutated"
    assert CURRENT[1]["footer_text"] == "today", "the caller's dict was handed out"


def test_every_shipped_layout_is_usable() -> None:
    for layout in LAYOUTS:
        assert is_usable(_record(layout=layout), LAYOUTS)


def test_the_record_s_options_are_not_shared_with_the_result() -> None:
    rec = _record()
    _, options = layout_and_options(rec, LAYOUTS, {}, CURRENT)
    options["footer_text"] = "mutated"
    assert rec["options"]["footer_text"] == "issued"


def test_the_public_view_leaves_the_options_out() -> None:
    assert public_view(_record()) == {
        "name": "Head office",
        "version": 3,
        "layout": "simple",
        "issued_at": "2026-12-01T09:30:00+00:00",
    }
    assert public_view(None) is None
    assert public_view({"name": "x"}) is None
    assert public_view("x") is None
