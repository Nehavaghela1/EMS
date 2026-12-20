"""Package 11 — the settings engine's pure parts (no database).

R1  Each level of the chain beats every level below it:
    person > group > department > location > employment type > company > default.
R2  An override about someone else never applies.
R3  Two same-level overrides that both apply: the most recently set wins, and the
    loser is reported as tied. An exact timestamp tie is decided by id, not load order.
R4  No person named: only the company value and the default can answer.
R5  depends_on (S68): no dependency is active; a listed value activates; another
    value does not; with no values listed, "set" (truthy) activates.
R6  The explanation names the rule: "System default", "Company value", or the scope,
    who set it and when, and says when a tie was broken.
R7  Import filter (S17): statutory, country-specific and one-company values never
    travel; an ordinary setting does.
R8  The catalogue is sound for package 11: every setting sits in a real box and page,
    every choice of a choice setting has a consequence sentence (S67), consequences
    name only real choices, dependencies point at real keys and real values, a custom
    value needs a validator, override scopes are real scope types.
R9  allow_custom (S66): a custom value is accepted when valid and refused when not.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from app.core.settings_catalogue import (
    BOXES,
    OVERRIDE_SCOPE_TYPES,
    SETTINGS,
    InvalidSettingValue,
    SettingType,
    import_exclusion,
    parse_value,
    shown_in_country,
)
from app.core.settings_resolver import (
    PRECEDENCE,
    OverrideCandidate,
    PersonScopes,
    Resolution,
    applies_to,
    explain,
    is_active,
    resolve,
)

T0 = datetime(2026, 3, 3, 9, 0, tzinfo=UTC)
PERSON = PersonScopes(
    employee_id="e1",
    group_ids=frozenset({"g1", "g2"}),
    department_id="d1",
    location_id="l1",
    employment_type="full_time",
)
MATCHING_VALUE = {
    "employee": "e1",
    "group": "g1",
    "department": "d1",
    "location": "l1",
    "employment_type": "full_time",
}


def _o(scope_type: str, value: object, *, scope_value: str | None = None, at=T0, oid=None):
    return OverrideCandidate(
        id=oid or f"{scope_type}-{value}",
        scope_type=scope_type,
        scope_value=scope_value if scope_value is not None else MATCHING_VALUE[scope_type],
        value=value,
        set_at=at,
    )


def _resolve(overrides, scopes=PERSON, *, company_set=True):
    return resolve(
        overrides, scopes, company_value="company", company_value_set=company_set, default="dflt"
    )


# --------------------------------------------------------------------------- R1


def test_R1_chain_order_is_the_package_11_order():
    assert PRECEDENCE == ("employee", "group", "department", "location", "employment_type")
    assert OVERRIDE_SCOPE_TYPES == PRECEDENCE


@pytest.mark.parametrize("winner_index", range(len(PRECEDENCE)))
def test_R1_each_level_beats_every_level_below_it(winner_index):
    """Overrides at the winner's level and every level below it: the winner answers.
    The lower ones are set LATER, so recency cannot be what decides."""
    levels = PRECEDENCE[winner_index:]
    overrides = [
        _o(level, f"v-{level}", at=T0 + timedelta(days=i)) for i, level in enumerate(levels)
    ]
    res = _resolve(overrides)
    assert res.source == "override"
    assert res.value == f"v-{PRECEDENCE[winner_index]}"
    assert res.winner is not None and res.winner.scope_type == PRECEDENCE[winner_index]
    assert res.tied == ()


def test_R1_every_level_beats_the_company_value():
    for level in PRECEDENCE:
        assert _resolve([_o(level, "x")]).value == "x"


def test_R1_company_value_beats_the_default_and_default_is_last():
    assert _resolve([]) == Resolution(value="company", source="company")
    assert _resolve([], company_set=False) == Resolution(value="dflt", source="default")


# --------------------------------------------------------------------------- R2


@pytest.mark.parametrize("level", PRECEDENCE)
def test_R2_an_override_about_someone_else_never_applies(level):
    other = _o(level, "theirs", scope_value="someone-else")
    assert not applies_to(other, PERSON)
    assert _resolve([other]).source == "company"


def test_R2_a_person_missing_a_scope_matches_no_override_of_that_scope():
    bare = PersonScopes(employee_id="e1")
    for level in ("department", "location", "employment_type", "group"):
        assert not applies_to(_o(level, "x"), bare)
    assert applies_to(_o("employee", "x"), bare)
    assert not applies_to(_o("employee", "x"), PersonScopes())
    assert not applies_to(replace(_o("group", "x"), scope_type="planet"), PERSON)


# --------------------------------------------------------------------------- R3


def test_R3_two_groups_both_apply_the_most_recently_set_wins():
    older = _o("group", "older", scope_value="g1", at=T0)
    newer = _o("group", "newer", scope_value="g2", at=T0 + timedelta(minutes=1))
    for order in ([older, newer], [newer, older]):
        res = _resolve(order)
        assert res.value == "newer"
        assert res.winner == newer
        assert res.tied == (older,)


def test_R3_three_groups_the_tied_list_is_newest_first():
    a = _o("group", "a", scope_value="g1", at=T0)
    b = _o("group", "b", scope_value="g2", at=T0 + timedelta(hours=2))
    c = replace(_o("group", "c", scope_value="g1", at=T0 + timedelta(hours=1)), id="c")
    res = _resolve([a, b, c])
    assert res.value == "b"
    assert res.tied == (c, a)


def test_R3_a_group_the_person_is_not_in_does_not_tie():
    mine = _o("group", "mine", scope_value="g1", at=T0)
    theirs = _o("group", "theirs", scope_value="g9", at=T0 + timedelta(days=1))
    res = _resolve([mine, theirs])
    assert res.value == "mine"
    assert res.tied == ()


def test_R3_an_exact_timestamp_tie_is_decided_by_id_not_load_order():
    x = _o("group", "x", scope_value="g1", oid="aaa")
    y = _o("group", "y", scope_value="g2", oid="bbb")
    assert _resolve([x, y]).value == _resolve([y, x]).value == "y"


# --------------------------------------------------------------------------- R4


def test_R4_no_person_named_only_company_or_default_answer():
    overrides = [_o(level, level) for level in PRECEDENCE]
    assert resolve(
        overrides, None, company_value="c", company_value_set=True, default="d"
    ) == Resolution(value="c", source="company")
    assert resolve(
        overrides, None, company_value="c", company_value_set=False, default="d"
    ) == Resolution(value="d", source="default")


# --------------------------------------------------------------------------- R5


def test_R5_depends_on():
    assert is_active(None, (), {}) is True
    assert is_active("a", ("x", "y"), {"a": "y"}) is True
    assert is_active("a", ("x", "y"), {"a": "z"}) is False
    assert is_active("a", ("x",), {}) is False
    assert is_active("a", (), {"a": "some text"}) is True
    assert is_active("a", (), {"a": ""}) is False
    assert is_active("a", (), {"a": False}) is False
    assert is_active("a", (), {}) is False


# --------------------------------------------------------------------------- R6


def test_R6_explanations():
    assert explain(Resolution(value=1, source="default")) == "System default"
    assert explain(Resolution(value=1, source="company")) == "Company value"
    chennai = replace(_o("location", "x"), scope_label="Chennai office", set_by="Priya", set_at=T0)
    res = Resolution(value="x", source="override", winner=chennai)
    assert (
        explain(res, when="3 March 2026")
        == "Chennai office (location) override, set by Priya on 3 March 2026"
    )
    assert explain(res) == "Chennai office (location) override, set by Priya"
    unnamed = replace(chennai, set_by=None, scope_label="")
    assert (
        explain(Resolution(value="x", source="override", winner=unnamed), when="3 March 2026")
        == "l1 (location) override, set on 3 March 2026"
    )
    assert explain(Resolution(value="x", source="override", winner=unnamed)) == (
        "l1 (location) override"
    )
    loser = replace(_o("group", "y", scope_value="g1"), scope_label="Night crew")
    winner = replace(_o("group", "z", scope_value="g2"), scope_label="Sales")
    tied = Resolution(value="z", source="override", winner=winner, tied=(loser,))
    assert explain(tied) == (
        "Sales (group) override. Also matches Night crew; the most recently set override wins"
    )
    # Two others tied: both named, comma-separated (killed mutant explain_32).
    third = replace(_o("group", "w", scope_value="g3"), scope_label="", set_at=T0)
    two = Resolution(value="z", source="override", winner=winner, tied=(loser, third))
    assert explain(two) == (
        "Sales (group) override. Also matches Night crew, g3; the most recently set override wins"
    )


# --------------------------------------------------------------------------- R7


def test_R7_import_filter():
    ordinary = SETTINGS["locale.date_format"]
    assert import_exclusion(ordinary) is None
    assert import_exclusion(replace(ordinary, statutory=True)) == (
        "Statutory settings are never imported."
    )
    assert import_exclusion(replace(ordinary, country="IN")) == (
        "Country-specific settings are never imported."
    )
    assert import_exclusion(replace(ordinary, portable=False)) == (
        "This value describes one company and is not imported."
    )
    # Statutory is named first even when the setting is also country-bound.
    both = replace(ordinary, statutory=True, country="IN", portable=False)
    assert import_exclusion(both) == "Statutory settings are never imported."
    assert import_exclusion(SETTINGS["payroll.portal_contact_email"]) is not None


def test_R7_country_condition():
    spec = replace(SETTINGS["locale.date_format"], country="IN")
    assert shown_in_country(spec, "IN")
    assert shown_in_country(spec, "in")
    assert not shown_in_country(spec, "AE")
    assert not shown_in_country(spec, None)
    assert shown_in_country(SETTINGS["locale.date_format"], "AE")


# --------------------------------------------------------------------------- R8


def test_R8_every_setting_sits_in_a_real_box_and_page():
    for spec in SETTINGS.values():
        assert spec.box in BOXES, spec.key
        assert spec.page in dict(BOXES[spec.box].pages), spec.key


def test_R8_every_choice_has_a_consequence_sentence():
    for spec in SETTINGS.values():
        if spec.type is SettingType.choice:
            assert set(spec.consequence) == set(spec.choices), spec.key
            for sentence in spec.consequence.values():
                assert sentence.endswith("."), (spec.key, sentence)
                assert len(sentence) > 15, (spec.key, sentence)
        assert set(spec.consequence) <= set(spec.choices), spec.key
        assert set(spec.choice_labels) <= set(spec.choices), spec.key


def test_R8_dependencies_point_at_real_keys_and_values():
    for spec in SETTINGS.values():
        if spec.depends_on is None:
            assert spec.depends_on_values == (), spec.key
            continue
        parent = SETTINGS[spec.depends_on]
        assert parent.key != spec.key
        if parent.choices:
            assert set(spec.depends_on_values) <= set(parent.choices), spec.key


def test_R8_custom_values_and_scopes_are_declared_properly():
    for spec in SETTINGS.values():
        if spec.allow_custom:
            assert spec.type is SettingType.choice, spec.key
            assert spec.custom_validator is not None, spec.key
        assert set(spec.override_scopes) <= set(OVERRIDE_SCOPE_TYPES), spec.key
        assert spec.scopes == (spec.override_scopes or OVERRIDE_SCOPE_TYPES)


def test_R8_money_settings_are_marked_as_affecting_pay():
    for key in (
        "payroll.working_days_basis",
        "payroll.raise_round_to",
        "attendance.pay_mode",
        "attendance.full_day_hours",
        "attendance.weekend_days",
    ):
        assert SETTINGS[key].affects_pay, key
    assert not SETTINGS["locale.date_format"].affects_pay


# --------------------------------------------------------------------------- R9


def test_R9_custom_value_accepted_when_valid_and_refused_when_not():
    spec = SETTINGS["payroll.raise_round_to"]
    assert parse_value(spec, "10") == "10"
    assert parse_value(spec, "50") == "50"
    assert parse_value(spec, " 250 ") == "250"
    assert parse_value(spec, "100000") == "100000"
    assert parse_value(spec, "1") == "1"
    for bad in ("0", "100001", "abc", "12.5", "-5", "", 500, True, None, [5]):
        with pytest.raises(InvalidSettingValue):
            parse_value(spec, bad)
    # A choice setting without allow_custom still refuses anything off its list.
    with pytest.raises(InvalidSettingValue):
        parse_value(SETTINGS["locale.date_format"], "YYYY/MM/DD")
