# ruff: noqa: F811
"""Package 19 (S58): a payslip's template is frozen at issue.

T1  Issue a payslip, change the template, reissue: the document is drawn exactly as
    before (done point 11). A payslip issued after the change takes the new template.
T2  The frozen record is visible: the payslip says which template (name, version,
    layout) produced it, and never returns the options.
"""

from __future__ import annotations

from typing import Any

from tests.rules.test_5_4_payroll_runs import (  # noqa: F401
    _fill,
    _filled_world,
    _make_run,
    _month_back,
    _seed_statutory,
    world,
)
from tests.rules.test_43_payroll_documents import (  # noqa: F401
    PAYSLIPS,
    TPL,
    _my_payslip_id,
    _released,
    capture,
)


def _download(client, w: dict[str, Any], item_id: str, cap) -> dict[str, Any]:
    resp = client.get(f"{PAYSLIPS}/me/{item_id}/pdf", headers=w["emp"]["h"])
    assert resp.status_code == 200, resp.text
    return cap.last


def _issued(client, db, w: dict[str, Any]) -> str:
    _filled_world(db, w)
    _released(client, w, w["year"], w["month"])
    return _my_payslip_id(client, w, w["year"], w["month"])


def _issued_record(client, w: dict[str, Any], item_id: str) -> dict[str, Any]:
    resp = client.get(f"{PAYSLIPS}/me", headers=w["emp"]["h"])
    assert resp.status_code == 200, resp.text
    return next(i for i in resp.json()["items"] if i["id"] == item_id)["issued_template"]


# --- T1 --------------------------------------------------------------------------------


def test_T1_a_reissued_payslip_is_drawn_with_the_template_it_was_issued_with(
    client, db, world, capture
) -> None:
    h = world["hr1"]
    assert (
        client.put(
            f"{TPL}/payslip/simple", headers=h, json={"footer_text": "Issued wording."}
        ).status_code
        == 200
    )
    assert client.post(f"{TPL}/payslip/simple/default", headers=h).status_code == 200
    item_id = _issued(client, db, world)
    first = _download(client, world, item_id, capture)

    # The template changes several times after issue: new wording, new colour, new
    # default layout, then the new default is reset to the catalogue.
    for body in ({"footer_text": "Changed later."}, {"accent_color": "#ff0000"}):
        assert client.put(f"{TPL}/payslip/simple", headers=h, json=body).status_code == 200
    assert (
        client.put(
            f"{TPL}/payslip/professional", headers=h, json={"footer_text": "Another one."}
        ).status_code
        == 200
    )
    assert client.post(f"{TPL}/payslip/professional/default", headers=h).status_code == 200
    assert client.delete(f"{TPL}/payslip/simple", headers=h).status_code == 200

    again = _download(client, world, item_id, capture)
    assert again["layout"] == first["layout"] == "simple"
    assert again["options"] == first["options"], "T1: the reissued payslip changed"
    assert again["options"]["footer_text"] == "Issued wording."
    assert again["doc"] == first["doc"]


def test_T1_a_payslip_issued_after_the_change_uses_the_new_template(
    client, db, world, capture
) -> None:
    """The freeze is per payslip: the next one issued takes today's template."""
    h = world["hr1"]
    item_id = _issued(client, db, world)
    assert (
        client.put(f"{TPL}/payslip/standard", headers=h, json={"footer_text": "Later."}).status_code
        == 200
    )
    assert _download(client, world, item_id, capture)["options"]["footer_text"] == ""

    # The company issues another payslip after the change (a run for the month before,
    # done late): that one carries the new wording.
    other = _month_back(2)
    for who in ("emp", "manager"):
        _fill(db, world["ctx"], world[who]["id"], *other)
    _released(client, world, *other)
    later_id = _my_payslip_id(client, world, *other)
    assert _download(client, world, later_id, capture)["options"]["footer_text"] == "Later."


# --- T2 --------------------------------------------------------------------------------


def test_T2_the_payslip_names_the_template_that_produced_it(client, db, world) -> None:
    h = world["hr1"]
    assert client.post(f"{TPL}/payslip/elegant/default", headers=h).status_code == 200
    item_id = _issued(client, db, world)
    assert client.post(f"{TPL}/payslip/mini/default", headers=h).status_code == 200

    resp = client.get(f"{PAYSLIPS}/me", headers=world["emp"]["h"])
    assert resp.status_code == 200, resp.text
    item = next(i for i in resp.json()["items"] if i["id"] == item_id)
    assert item["issued_template"]["layout"] == "elegant"
    assert item["issued_template"]["name"] == "Elegant"
    assert item["issued_template"]["version"] >= 1
    assert item["issued_template"]["issued_at"]
    assert "options" not in item["issued_template"], "T2: the options are not returned"


def test_T2_the_record_holds_the_name_and_version_in_use_at_issue(client, db, world) -> None:
    h = world["hr1"]
    assert (
        client.put(f"{TPL}/payslip/standard", headers=h, json={"name": "Head office"}).status_code
        == 200
    )
    assert (
        client.put(f"{TPL}/payslip/standard", headers=h, json={"footer_text": "v2"}).status_code
        == 200
    )
    item_id = _issued(client, db, world)
    assert (
        client.put(f"{TPL}/payslip/standard", headers=h, json={"footer_text": "v3"}).status_code
        == 200
    )
    record = _issued_record(client, world, item_id)
    assert (record["name"], record["version"], record["layout"]) == ("Head office", 2, "standard")
