"""Unit tests for Package 12 pure functions (mutation-tested)."""

import uuid
from decimal import Decimal

from app.modules.performance.library_service import tag_matches_employee
from app.modules.performance.methods_service import feedback_reach_allows
from app.modules.performance.skills_service import compute_potential_pct


def test_compute_potential_pct() -> None:
    assert compute_potential_pct([]) == Decimal("0.00")
    assert compute_potential_pct([1]) == Decimal("25.00")
    assert compute_potential_pct([4]) == Decimal("100.00")
    assert compute_potential_pct([2, 3]) == Decimal("62.50")
    assert compute_potential_pct([1, 2, 3]) == Decimal("50.00")


def test_tag_matches_employee() -> None:
    desig = uuid.uuid4()
    dept = uuid.uuid4()
    loc = uuid.uuid4()
    other = uuid.uuid4()

    # No criteria -> never matches
    assert not tag_matches_employee(
        tag_designation_id=None,
        tag_department_id=None,
        tag_role=None,
        tag_location_id=None,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )
    # Single criterion match & mismatch
    assert tag_matches_employee(
        tag_designation_id=desig,
        tag_department_id=None,
        tag_role=None,
        tag_location_id=None,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )
    assert not tag_matches_employee(
        tag_designation_id=other,
        tag_department_id=None,
        tag_role=None,
        tag_location_id=None,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )
    assert not tag_matches_employee(
        tag_designation_id=None,
        tag_department_id=other,
        tag_role=None,
        tag_location_id=None,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )
    assert not tag_matches_employee(
        tag_designation_id=None,
        tag_department_id=None,
        tag_role="manager",
        tag_location_id=None,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )
    assert not tag_matches_employee(
        tag_designation_id=None,
        tag_department_id=None,
        tag_role=None,
        tag_location_id=other,
        emp_designation_id=desig,
        emp_department_id=dept,
        emp_role="employee",
        emp_location_id=loc,
    )


def test_feedback_reach_allows() -> None:
    d1 = uuid.uuid4()
    d2 = uuid.uuid4()

    # reporting_manager requires giver_is_reporting_manager
    assert not feedback_reach_allows(
        reach_setting="organization",
        feedback_type="reporting_manager",
        giver_department_id=d1,
        recipient_department_id=d1,
        giver_is_reporting_manager=False,
    )
    assert feedback_reach_allows(
        reach_setting="department",
        feedback_type="reporting_manager",
        giver_department_id=d1,
        recipient_department_id=d2,
        giver_is_reporting_manager=True,
    )
    # 360 bounded by department reach
    assert not feedback_reach_allows(
        reach_setting="department",
        feedback_type="360",
        giver_department_id=d1,
        recipient_department_id=d2,
        giver_is_reporting_manager=False,
    )
    assert not feedback_reach_allows(
        reach_setting="department",
        feedback_type="360",
        giver_department_id=None,
        recipient_department_id=d1,
        giver_is_reporting_manager=False,
    )
    assert feedback_reach_allows(
        reach_setting="department",
        feedback_type="360",
        giver_department_id=d1,
        recipient_department_id=d1,
        giver_is_reporting_manager=False,
    )
    assert feedback_reach_allows(
        reach_setting="organization",
        feedback_type="360",
        giver_department_id=d1,
        recipient_department_id=d2,
        giver_is_reporting_manager=False,
    )
