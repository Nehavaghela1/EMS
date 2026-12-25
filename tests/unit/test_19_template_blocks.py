"""Package 19 (S56): what a payslip template draws.

- ``ordered_blocks``, ``hidden_component_codes``, ``shown_rows``: the blocks, their order
  and the components a template leaves off;
- the renderer draws every layout with any blocks, in any order.
"""

from __future__ import annotations

import pytest

from app.core.document_layouts import (
    DOCUMENT_KINDS,
    PAYSLIP_BLOCKS,
    default_options,
    hidden_component_codes,
    layout_keys,
    ordered_blocks,
    shown_rows,
)

LAYOUTS = layout_keys(DOCUMENT_KINDS["payslip"])


# --- what a template draws -------------------------------------------------------------


def test_blocks_default_to_every_block_in_the_standard_order() -> None:
    assert ordered_blocks({}) == list(PAYSLIP_BLOCKS)
    defaults = default_options(DOCUMENT_KINDS["payslip"])
    assert ordered_blocks(defaults) == list(PAYSLIP_BLOCKS)


def test_block_order_moves_named_blocks_first_and_keeps_the_rest() -> None:
    got = ordered_blocks({"block_order": " net_pay , header,net_pay,bogus"})
    assert got == ["net_pay", "header", "details", "earnings", "deductions", "signature", "footer"]


def test_a_block_left_out_is_not_drawn() -> None:
    got = ordered_blocks({"blocks": ["footer", "header"], "block_order": "footer"})
    assert got == ["footer", "header"]
    assert ordered_blocks({"blocks": [], "block_order": ""}) == list(PAYSLIP_BLOCKS)


def test_hidden_component_codes_are_trimmed_and_upper_case() -> None:
    assert hidden_component_codes({"hidden_components": " spl, LTA ,,"}) == {"SPL", "LTA"}
    assert hidden_component_codes({}) == set()


def test_shown_rows_drop_only_the_hidden_codes() -> None:
    rows = [{"code": "BASIC"}, {"code": "spl"}, {"name": "no code"}]
    assert shown_rows(rows, {"hidden_components": "SPL"}) == [
        {"code": "BASIC"},
        {"name": "no code"},
    ]
    assert shown_rows(rows, {}) == rows


# --- the renderer -------------------------------------------------------------------------


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize(
    "blocks,order",
    [
        (list(PAYSLIP_BLOCKS), "footer,deductions,earnings,header"),
        (["earnings"], ""),
        (["deductions", "net_pay"], "net_pay"),
        (["header", "details", "earnings", "net_pay"], "earnings,header"),
    ],
)
def test_every_layout_draws_any_blocks_in_any_order(layout, blocks, order) -> None:
    from app.modules.payroll.document_render import Line, PayslipDoc, render_payslip

    doc = PayslipDoc(
        company_name="Acme",
        address_lines=["1 Road", "Pune"],
        title="Payslip",
        details=[("Employee Name", "Asha Rao")],
        net_pay="₹97,870.00",
        net_label="Total Net Pay",
        days_line="Paid days: 28",
        earnings=[Line("Basic", "₹60,000.00", "₹5,40,000.00")],
        deductions=[Line("PF", "₹1,800.00")],
        gross_total="₹60,000.00",
        deductions_total="₹1,800.00",
    )
    options = {
        **default_options(DOCUMENT_KINDS["payslip"]),
        "blocks": blocks,
        "block_order": order,
        "font_size": "10.5",
        "footer_text": "Questions? Ask HR.",
    }
    assert render_payslip(doc, layout, options, None).startswith(b"%PDF")
