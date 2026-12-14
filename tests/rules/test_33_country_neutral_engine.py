"""Work prompt 33 — the payslip engine stops assuming India.

E1  India's payslips are identical to the paisa: five engine scenarios (ESI, the January and
    April ends of the tax year, both regimes, LWF, loss of pay, one-off lines, a mid-month
    raise, a leaver, the ESI exemption) and an end-to-end run, every line code and amount
    pinned from the code before this package (commit b4d01de, captured in a worktree).
E2  A country whose pack has no income tax gets no fiscal-year computation and no tax line,
    even with a stored switch saying on, and nothing raises; the engine never falls back to
    an April year when none is given.
E3  The engine asks for the country's schemes, not named Indian ones: a test-only pack for a
    fictional country with an invented engine-shaped scheme and an invented percentage
    scheme, each with a seeded rate row, gives a payslip with exactly those lines.
E4  The switch defaults of a new config follow the pack, read from the stored row before
    any masking runs.
E5  The professional-tax leaver rule applies for the state whose slab rows carry it and not
    for a state whose rows do not; both read from data.
E6  The CTC convention and the basic fallback both come from the pack; India's values are
    unchanged (E1), the UAE's are none.
"""

import dataclasses
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.payroll_packs import PACKS, ContributionScheme, PayrollPack, pack_for
from app.db.rls import bind_tenant_to_session
from app.db.seed.pt_slabs import GUJARAT_SLABS
from app.modules.hr.models import ResignationStatus
from app.modules.payroll.models import PtSlab, StatutoryConfig, StatutoryRate
from app.modules.payroll.payslip_engine import (
    ComponentSpec,
    OneOffLine,
    PayslipInput,
    PTSlabSpec,
    SalarySegment,
    StatutoryConfigSpec,
    TaxSlabSpec,
    calculate_payslip,
)
from tests.rules.test_5_2_statutory_rates import CONFIG, _ded
from tests.rules.test_5_2_statutory_rates import rworld as rworld
from tests.rules.test_5_4_payroll_runs import (
    _filled_world,
    _make_run,
    _month_back,
    _set_flags,
    _staff,
    _structure,
)
from tests.rules.test_5_4_payroll_runs import _item_for as _item_for
from tests.rules.test_5_4_payroll_runs import _seed_statutory as _seed_statutory
from tests.rules.test_5_4_payroll_runs import world as world
from tests.rules.test_27_second_country import INDIAN_CODES, _items, _set_country
from tests.rules.test_27_second_country import ae as ae

D = Decimal

# ------------------------------------------------------------------ India's inputs


def _india_rates() -> tuple[Any, Any]:
    """India's EPF and ESI specs, built from India's pack (key, line label, CTC convention)
    and the figures of the scenario rows."""
    from app.modules.payroll.payslip_engine import EsiRateSpec, PfRateSpec

    pack = pack_for("IN")
    assert pack is not None
    by_shape = {r.shape: (key, r) for key, r in pack.rated_schemes.items()}
    pf_key, pf_rule = by_shape["provident_fund"]
    esi_key, esi_rule = by_shape["state_insurance"]
    pf = PfRateSpec(
        D("12.00"),
        D("12.00"),
        D("15000.00"),
        code=pf_key.upper(),
        line_label=pf_rule.line_label,
        employer_share_in_ctc=pf_key in pack.ctc_includes_employer_share,
    )
    esi = EsiRateSpec(
        D("0.75"),
        D("3.25"),
        D("21000.00"),
        D("176.00"),
        code=esi_key.upper(),
        line_label=esi_rule.line_label,
    )
    return pf, esi


def _gujarat_pt() -> list[PTSlabSpec]:
    """Gujarat's two slabs, with the leaver rule the seed rows carry."""
    rule = {row["leaver_rule"] for row in GUJARAT_SLABS}
    assert len(rule) == 1
    leaver = rule.pop()
    return [
        PTSlabSpec("Gujarat", D("0.00"), D("11999.99"), D("0.00"), leaver_rule=leaver),
        PTSlabSpec("Gujarat", D("12000.00"), None, D("200.00"), leaver_rule=leaver),
    ]


NEW_RULES = {
    "standard_deduction": "75000.00",
    "rebate_87a": {"income_limit": "1200000.00", "max_rebate": "60000.00"},
}
OLD_RULES = {
    "standard_deduction": "50000.00",
    "rebate_87a": {"income_limit": "500000.00", "max_rebate": "12500.00"},
}


def _slabs(fy: str) -> list[TaxSlabSpec]:
    new = [
        (0, 400000, 0),
        (400000, 800000, 5),
        (800000, 1200000, 10),
        (1200000, 1600000, 15),
        (1600000, 2000000, 20),
        (2000000, 2400000, 25),
        (2400000, None, 30),
    ]
    old = [(0, 250000, 0), (250000, 500000, 5), (500000, 1000000, 20), (1000000, None, 30)]
    out = []
    for regime, rows, rules in (("new", new, NEW_RULES), ("old", old, OLD_RULES)):
        for lo, hi, rate in rows:
            out.append(
                TaxSlabSpec(
                    "IN", fy, regime, D(lo), None if hi is None else D(hi), D(rate), D("4"), rules
                )
            )
    return out


COMPONENTS = [
    ComponentSpec("BASIC", "Basic", "earning", "percentage", D("50"), "ctc", display_order=1),
    ComponentSpec("HRA", "HRA", "earning", "percentage", D("40"), "basic", display_order=2),
    ComponentSpec("SPECIAL", "Special", "earning", "balance", display_order=3),
]


def _india(**over: Any) -> PayslipInput:
    pf, esi = _india_rates()
    pack = pack_for("IN")
    assert pack is not None
    base: dict[str, Any] = {
        "ctc_annual": D("240000.00"),
        "components": COMPONENTS,
        "statutory": StatutoryConfigSpec(
            pf_enabled=True,
            esi_enabled=True,
            pt_enabled=True,
            pt_state="Gujarat",
            tds_enabled=True,
            default_tax_regime="new",
        ),
        "pt_slabs": _gujarat_pt(),
        "tax_slabs": _slabs("2026-2027"),
        "month": 6,
        "year": 2026,
        "financial_year": "2026-2027",
        "working_days": D("30"),
        "present_days": D("30"),
        "paid_leave_days": D("0"),
        "lop_days": D("0"),
        "pf_rate": pf,
        "esi_rate": esi,
        "fiscal_year_start_month": pack.fiscal_year_start_month,
    }
    base.update(over)
    return PayslipInput(**base)


def _scenarios() -> dict[str, PayslipInput]:
    on = {
        "pf_enabled": True,
        "esi_enabled": True,
        "pt_enabled": True,
        "pt_state": "Gujarat",
        "tds_enabled": True,
    }
    return {
        "low_esi": _india(),
        "high_jan_new": _india(
            ctc_annual=D("2400000.00"),
            statutory=StatutoryConfigSpec(
                **on,
                lwf_enabled=True,
                lwf_employee_amount=D("6.00"),
                lwf_months=(6, 12, 1),
                default_tax_regime="new",
            ),
            month=1,
            year=2027,
            working_days=D("31"),
            present_days=D("31"),
            tds_paid_ytd=D("150000.00"),
            gross_earned_ytd=D("1700000.00"),
        ),
        "old_april_lop_oneoff": _india(
            ctc_annual=D("1800000.00"),
            statutory=StatutoryConfigSpec(
                **on, pf_restrict_to_ceiling=False, default_tax_regime="old"
            ),
            month=4,
            year=2026,
            present_days=D("28"),
            lop_days=D("2"),
            one_off_earnings=[OneOffLine("BONUS", "Bonus", D("25000.00"), True)],
            one_off_deductions=[OneOffLine("RECOVERY", "Recovery", D("1234.56"))],
        ),
        "leaver_segments": _india(
            ctc_annual=D("720000.00"),
            month=7,
            year=2026,
            working_days=D("31"),
            present_days=D("10"),
            lop_days=D("21"),
            last_working_date=date(2026, 7, 10),
            segments=[
                SalarySegment(
                    "a", date(2026, 7, 1), date(2026, 7, 5), 5, D("600000.00"), COMPONENTS, D("0")
                ),
                SalarySegment(
                    "b",
                    date(2026, 7, 6),
                    date(2026, 7, 31),
                    26,
                    D("720000.00"),
                    COMPONENTS,
                    D("21"),
                ),
            ],
        ),
        "esi_exempt": _india(ctc_annual=D("60000.00"), month=9),
    }


#: Printed by the engine at b4d01de (before this package) for the same five inputs, by
#: /private/tmp/.../wp33_scenarios_old.py run in a worktree of that commit: earnings,
#: deductions, employer lines, then (gross, total deductions, net, employer cost).
PINNED_ENGINE: dict[str, tuple[list, list, list, tuple[str, str, str, str]]] = {
    "low_esi": (
        [("BASIC", "10000.00"), ("HRA", "4000.00"), ("SPECIAL", "4800.00")],
        [("EPF_EE", "1200.00"), ("ESI_EE", "141.00"), ("PT", "200.00")],
        [("EPF_ER", "1200.00"), ("ESI_ER", "611.00")],
        ("18800.00", "1541.00", "17259.00", "20611.00"),
    ),
    "high_jan_new": (
        [("BASIC", "100000.00"), ("HRA", "40000.00"), ("SPECIAL", "58200.00")],
        [("EPF_EE", "1800.00"), ("PT", "200.00"), ("LWF", "6.00"), ("TDS", "38365.33")],
        [("EPF_ER", "1800.00")],
        ("198200.00", "40371.33", "157828.67", "200000.00"),
    ),
    "old_april_lop_oneoff": (
        [
            ("BASIC", "70000.00"),
            ("HRA", "28000.00"),
            ("SPECIAL", "33600.00"),
            ("BONUS", "25000.00"),
        ],
        [("EPF_EE", "8400.00"), ("PT", "200.00"), ("TDS", "27092.00"), ("RECOVERY", "1234.56")],
        [("EPF_ER", "8400.00")],
        ("156600.00", "36926.56", "119673.44", "165000.00"),
    ),
    "leaver_segments": (
        [("BASIC", "8870.97"), ("HRA", "3548.38"), ("SPECIAL", "4741.94")],
        [("EPF_EE", "1064.52"), ("PT", "64.52")],
        [("EPF_ER", "1064.52")],
        ("17161.29", "1129.04", "16032.25", "18225.81"),
    ),
    "esi_exempt": (
        [("BASIC", "2500.00"), ("HRA", "1000.00"), ("SPECIAL", "1200.00")],
        [("EPF_EE", "300.00"), ("ESI_EE", "0.00")],
        [("EPF_ER", "300.00"), ("ESI_ER", "152.75")],
        ("4700.00", "300.00", "4400.00", "5152.75"),
    ),
}

#: The 5.4 world's two employees in a full month, from the run at b4d01de (both identical).
PINNED_RUN = (
    [("BASIC", "25000.00"), ("HRA", "10000.00"), ("SPECIAL", "12000.00")],
    [("EPF_EE", "3000.00"), ("PT", "200.00")],
    [("EPF_ER", "3000.00")],
    ("47000.00", "3200.00", "43800.00", "50000.00"),
)

#: What every Indian config started with before this package (the old column defaults).
INDIA_DEFAULTS_BEFORE = {
    "pf_enabled": True,
    "esi_enabled": True,
    "pt_enabled": True,
    "lwf_enabled": False,
    "tds_enabled": True,
}


def _flat(out) -> tuple[list, list, list, tuple[str, str, str, str]]:
    return (
        [(e.code, str(e.amount)) for e in out.earnings],
        [(e.code, str(e.amount)) for e in out.deductions],
        [(e.code, str(e.amount)) for e in out.employer_contributions],
        (
            str(out.gross_salary),
            str(out.total_deductions),
            str(out.net_salary),
            str(out.employer_cost),
        ),
    )


def _item_lines(item) -> tuple[list, list, list, tuple[str, str, str, str]]:
    return (
        [(d["code"], d["amount"]) for d in item.earnings_json],
        [(d["code"], d["amount"]) for d in item.deductions_json],
        [(d["code"], d["amount"]) for d in (item.employer_contributions_json or [])],
        (
            str(item.gross_salary),
            str(item.total_deductions),
            str(item.net_salary),
            str(item.employer_cost),
        ),
    )


# ------------------------------------------------------------------- E1


@pytest.mark.parametrize("name", sorted(PINNED_ENGINE))
def test_E1_india_engine_figures_are_unchanged_to_the_paisa(name: str) -> None:
    assert _flat(calculate_payslip(_scenarios()[name])) == PINNED_ENGINE[name], name


def test_E1b_an_india_run_is_unchanged_line_by_line(client, db, world) -> None:
    _filled_world(db, world)
    run = _make_run(client, world["hr1"], world["year"], world["month"])
    items = _items(db, world["ctx"], run["id"])
    assert len(items) == 2
    for item in items:
        assert _item_lines(item) == PINNED_RUN, _item_lines(item)


# ------------------------------------------------------------------- E2


def test_E2_no_income_tax_means_no_fiscal_year_and_no_tax_line() -> None:
    from app.core.payroll_packs import fiscal_year_label, switch_defaults

    ae_pack = pack_for("AE")
    assert ae_pack is not None and ae_pack.fiscal_year_start_month is None
    assert "income_tax" not in ae_pack.schemes
    assert fiscal_year_label(ae_pack.fiscal_year_start_month, 2026, 6) is None
    assert switch_defaults("AE")["tds_enabled"] is False
    out = calculate_payslip(
        _india(
            statutory=StatutoryConfigSpec(**{k: v for k, v in switch_defaults("AE").items()}),
            financial_year=None,
            fiscal_year_start_month=None,
            pf_rate=None,
            esi_rate=None,
            pt_slabs=[],
            tax_slabs=[],
        )
    )
    assert [d.code for d in out.deductions] == []
    # No employer share inside the CTC and no deduction: the whole month's CTC is paid.
    assert out.net_salary == out.gross_salary == D("20000.00")


def test_E2b_the_engine_never_assumes_an_april_year() -> None:
    from app.modules.payroll.payslip_engine import MissingRateError

    with pytest.raises(MissingRateError, match="no income-tax year"):
        calculate_payslip(_india(fiscal_year_start_month=None))
    # A calendar tax year (a test-only start month) moves the year end: in June, seven months
    # are left instead of India's ten, so the monthly tax is larger.
    jan = calculate_payslip(_india(ctc_annual=D("2400000.00"), fiscal_year_start_month=1))
    apr = calculate_payslip(_india(ctc_annual=D("2400000.00")))
    tds = {
        o: next(d.amount for d in out.deductions if d.code == "TDS")
        for o, out in (("jan", jan), ("apr", apr))
    }
    assert tds["jan"] != tds["apr"], tds


def test_E2c_an_AE_run_with_a_stored_tax_switch_has_no_year_and_no_tax(
    client, db, ae, monkeypatch
) -> None:
    from app.modules.payroll.repository import PayrollItemRepository

    def no_year(*_a: Any, **_k: Any) -> Decimal:
        raise AssertionError("E2: a country with no income tax has no year-to-date figures")

    monkeypatch.setattr(PayrollItemRepository, "get_ytd_gross_for_employee", no_year)
    monkeypatch.setattr(PayrollItemRepository, "get_ytd_tds_for_employee", no_year)
    bind_tenant_to_session(db, company_id=ae["ctx"].company_id, is_platform_admin=False)
    config = db.scalar(
        select(StatutoryConfig).where(StatutoryConfig.company_id == ae["ctx"].company_id)
    )
    assert config is not None
    config.tds_enabled = True  # a stored "on" from before the company moved country
    db.commit()
    _filled_world(db, ae)
    run = _make_run(client, ae["hr1"], ae["year"], ae["month"])
    for item in _items(db, ae["ctx"], run["id"]):
        codes = {d["code"] for d in item.deductions_json}
        assert "TDS" not in codes and not (codes & INDIAN_CODES), codes


# ------------------------------------------------------------------- E3


def _fictional_pack(**over: Any) -> PayrollPack:
    """A test-only country "ZZ": one invented engine-shaped scheme (zpf, priced like a
    provident fund) and one invented percentage scheme (zws), no income tax, nothing Indian."""
    from app.core.payroll_packs import RatedScheme

    base = PayrollPack(
        country="ZZ",
        currency="ZZD",
        currency_name="Zed Dollar",
        currency_symbol="Z$",
        schemes=frozenset({"zpf", "zws"}),
        fiscal_year_start_month=None,
        bank_identifier="iban",
        iban_length=20,
        tax_id_label=None,
        amount_words="international",
        minor_unit="Cent",
        contributions={
            "zws": ContributionScheme(label="ZWS", covers="everyone", wage_base="basic")
        },
        rated_schemes={
            "zpf": RatedScheme(
                label="ZPF", line_label="ZPF", switch="pf_enabled", shape="provident_fund"
            )
        },
        default_switches={"pf_enabled": True},
    )
    return dataclasses.replace(base, **over)


def _zz_rate(db: Session, scheme: str, ee: str, er: str) -> None:
    db.add(
        StatutoryRate(
            country="ZZ",
            scheme=scheme,
            employee_rate=D(ee),
            employer_rate=D(er),
            wage_ceiling=D("100000.00"),
            effective_from=date(2020, 1, 1),
            source_url="https://example.test/zz",
            source_title="Test-only rate for a fictional country",
            source_note="Test only.",
            verified_on=date(2020, 1, 1),
        )
    )
    db.commit()


@pytest.fixture
def zz(request: pytest.FixtureRequest, db: Session, company_a, monkeypatch) -> dict[str, Any]:
    monkeypatch.setitem(PACKS, "ZZ", _fictional_pack())
    _set_country(db, company_a.company_id, "ZZ", "ZZD")
    _zz_rate(db, "zpf", "5.000", "7.000")
    _zz_rate(db, "zws", "1.000", "2.000")
    w = request.getfixturevalue("world")
    return w


def test_E3_the_engine_asks_for_the_country_s_schemes(client, db, zz, monkeypatch) -> None:
    from app.modules.payroll.repository import StatutoryRateRepository

    switched = client.put(CONFIG, headers=zz["hr1"], json={"scheme_switches": {"zws": True}})
    assert switched.status_code == 200, switched.text
    asked: list[tuple[str, str]] = []
    original = StatutoryRateRepository.get_in_force

    def spy(self, country, scheme, on):  # type: ignore[no-untyped-def]
        asked.append((country, scheme))
        return original(self, country, scheme, on)

    monkeypatch.setattr(StatutoryRateRepository, "get_in_force", spy)
    _filled_world(db, zz)
    run = _make_run(client, zz["hr1"], zz["year"], zz["month"])
    assert set(asked) == {("ZZ", "zpf"), ("ZZ", "zws")}, asked
    items = _items(db, zz["ctx"], run["id"])
    assert len(items) == 2
    for item in items:
        earnings, deductions, employer, totals = _item_lines(item)
        # No employer share is inside this country's CTC: the balance is CTC less the rest.
        assert earnings == [("BASIC", "25000.00"), ("HRA", "10000.00"), ("SPECIAL", "15000.00")]
        assert deductions == [("ZPF_EE", "1250.00"), ("ZWS_EE", "250.00")], deductions
        assert employer == [("ZPF_ER", "1750.00"), ("ZWS_ER", "500.00")], employer
        assert totals[:3] == ("50000.00", "1500.00", "48500.00"), totals
        names = {d["name"] for d in item.deductions_json}
        assert names == {"Employee ZPF", "Employee ZWS"}, names


# ------------------------------------------------------------------- E4


def _fresh_config(client, db, ctx, headers) -> StatutoryConfig:
    """Drop the company's config row and let the service create it again; return the
    stored row (its raw columns, before any masking)."""
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    old = db.scalar(select(StatutoryConfig).where(StatutoryConfig.company_id == ctx.company_id))
    if old is not None:
        db.delete(old)
        db.commit()
    assert client.get(CONFIG, headers=headers).status_code == 200
    db.expire_all()
    bind_tenant_to_session(db, company_id=ctx.company_id, is_platform_admin=False)
    row = db.scalar(select(StatutoryConfig).where(StatutoryConfig.company_id == ctx.company_id))
    assert row is not None
    return row


def _switches(row: StatutoryConfig) -> dict[str, bool]:
    return {k: getattr(row, k) for k in INDIA_DEFAULTS_BEFORE}


def test_E4_switch_defaults_follow_the_pack_before_any_masking(
    client, db, company_a, monkeypatch
) -> None:
    from app.core.payroll_packs import switch_defaults

    # The engine and the model carry no country's defaults any more.
    spec = StatutoryConfigSpec()
    assert (spec.pf_enabled, spec.esi_enabled, spec.pt_enabled, spec.tds_enabled) == (
        False,
        False,
        False,
        False,
    )
    assert spec.default_tax_regime is None
    assert switch_defaults("IN") == INDIA_DEFAULTS_BEFORE
    assert not any(switch_defaults("AE").values())
    assert not any(switch_defaults("US").values()), "no pack: nothing starts on"

    row = _fresh_config(client, db, company_a, company_a.hr_headers)
    assert _switches(row) == INDIA_DEFAULTS_BEFORE
    assert row.default_tax_regime.value == "new"

    # A different India pack gives a different stored row: the row comes from the pack.
    changed = {
        "pf_enabled": False,
        "esi_enabled": True,
        "pt_enabled": False,
        "lwf_enabled": True,
        "tds_enabled": True,
    }
    monkeypatch.setitem(
        PACKS,
        "IN",
        dataclasses.replace(PACKS["IN"], default_switches=changed, default_tax_regime="old"),
    )
    row = _fresh_config(client, db, company_a, company_a.hr_headers)
    assert _switches(row) == changed
    assert row.default_tax_regime.value == "old"


def test_E4b_an_AE_config_is_stored_with_every_switch_off(client, db, company_a) -> None:
    _set_country(db, company_a.company_id, "AE", "AED")
    row = _fresh_config(client, db, company_a, company_a.hr_headers)
    assert not any(_switches(row).values()), _switches(row)


# ------------------------------------------------------------------- E5


def test_E5_the_leaver_rule_is_read_from_the_slab_row() -> None:
    last = date(2026, 4, 15)
    with_rule = _gujarat_pt()
    without = [dataclasses.replace(s, leaver_rule=None) for s in with_rule]
    base = {
        "ctc_annual": D("720000.00"),
        "statutory": StatutoryConfigSpec(pt_enabled=True, pt_state="Gujarat"),
        "pf_rate": None,
        "esi_rate": None,
        "month": 4,
        "last_working_date": last,
    }
    pt = {
        name: next(d.amount for d in calculate_payslip(_india(**base, pt_slabs=s)).deductions)
        for name, s in (("rule", with_rule), ("none", without))
    }
    assert pt == {"rule": D("100.00"), "none": D("200.00")}, pt


def _other_state_rows(db: Session, state: str) -> None:
    """The Gujarat amounts filed under another state, with no leaver rule on its rows."""
    for row in GUJARAT_SLABS:
        db.add(
            PtSlab(
                country="IN",
                state=state,
                income_min=row["income_min"],
                income_max=row["income_max"],
                monthly_amount=row["monthly_amount"],
                effective_from=row["effective_from"],
                source_url="https://example.test/pt",
                source_title="Test-only state slabs",
                verified_on=row["verified_on"],
            )
        )
    db.commit()


def _thirty_day_months(count: int) -> list[tuple[int, int]]:
    import calendar

    found = []
    for back in range(1, 14):
        year, month = _month_back(back)
        if calendar.monthrange(year, month)[1] == 30:
            found.append((year, month))
        if len(found) == count:
            return found
    raise AssertionError("not enough 30-day months in the last year")


def test_E5b_a_run_prorates_only_for_the_state_whose_rows_say_so(client, db, rworld) -> None:
    w = rworld
    (y1, m1), (y2, m2) = _thirty_day_months(2)
    leaver = _staff(client, db, w["ctx"], _structure(client, w["hr"]), ctc="180000.00", exempt=True)

    # Gujarat: its seeded rows carry "days_worked".
    _set_flags(
        db,
        w["ctx"],
        leaver["id"],
        resignation_status=ResignationStatus.approved,
        last_working_date=date(y1, m1, 15),
    )
    run = _make_run(client, w["hr"], y1, m1)
    item = _item_for(client, w["hr"], run["id"], leaver["id"])
    assert _ded(item, "PT") == "100.00", item

    # Another state whose rows carry no rule: the leaver pays the full month.
    _other_state_rows(db, "Testland")
    bind_tenant_to_session(db, company_id=w["ctx"].company_id, is_platform_admin=False)
    config = db.scalar(
        select(StatutoryConfig).where(StatutoryConfig.company_id == w["ctx"].company_id)
    )
    assert config is not None
    config.pt_state = "Testland"
    db.commit()
    _set_flags(db, w["ctx"], leaver["id"], last_working_date=date(y2, m2, 15))
    run = _make_run(client, w["hr"], y2, m2)
    assert _ded(_item_for(client, w["hr"], run["id"], leaver["id"]), "PT") == "200.00"


# ------------------------------------------------------------------- E6


def test_E6_the_ctc_convention_comes_from_the_pack(client, db, world, monkeypatch) -> None:
    ae_pack = pack_for("AE")
    assert ae_pack is not None and not ae_pack.ctc_includes_employer_share
    # India without its CTC convention: the employer PF no longer comes out of the balance.
    monkeypatch.setitem(
        PACKS, "IN", dataclasses.replace(PACKS["IN"], ctc_includes_employer_share=frozenset())
    )
    _filled_world(db, world)
    run = _make_run(client, world["hr1"], world["year"], world["month"])
    for item in _items(db, world["ctx"], run["id"]):
        earnings = dict((d["code"], d["amount"]) for d in item.earnings_json)
        assert earnings["SPECIAL"] == "15000.00", earnings  # 12000.00 with India's convention
        assert str(item.gross_salary) == "50000.00"


def test_E6b_the_basic_fallback_comes_from_the_pack(db, monkeypatch) -> None:
    from app.core.payroll_packs import NoBasicComponentError, basic_or_fallback
    from app.modules.payroll.service import PayrollRunService

    no_basic = [ComponentSpec("ALLOW", "Allowance", "earning", "fixed", D("50000.00"))]
    salary = SimpleNamespace(ctc=D("600000.00"))
    month = SimpleNamespace(month=6, year=2026)
    svc = PayrollRunService(db)
    assert svc._full_month_basic(salary, no_basic, month, "IN") == D("20000.00")  # 40%, as before
    assert basic_or_fallback("IN", D("123.45"), D("50000.00")) == D("123.45")
    with pytest.raises(NoBasicComponentError, match="no basic pay component"):
        svc._full_month_basic(salary, no_basic, month, "AE")
    monkeypatch.setitem(
        PACKS, "IN", dataclasses.replace(PACKS["IN"], basic_fallback_percent=D("50"))
    )
    assert svc._full_month_basic(salary, no_basic, month, "IN") == D("25000.00")


def test_E6c_india_line_names_come_from_the_pack() -> None:
    """India's line names are unchanged ("Employee PF", "Employer ESI"): they come from the
    pack's line labels now."""
    out = calculate_payslip(_scenarios()["low_esi"])
    names = {(d.code, d.name) for d in [*out.deductions, *out.employer_contributions]}
    assert names == {
        ("EPF_EE", "Employee PF"),
        ("ESI_EE", "Employee ESI"),
        ("PT", "Professional Tax"),
        ("EPF_ER", "Employer PF"),
        ("ESI_ER", "Employer ESI"),
    }, names
