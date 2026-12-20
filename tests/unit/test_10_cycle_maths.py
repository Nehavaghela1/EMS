"""Package 10: the pure calculations behind scores, hikes, normalization and periods."""

from decimal import Decimal

from app.modules.performance.cycle_service import (
    band_for,
    final_score,
    hike_amount,
    hike_budget,
    method_average,
    normalization_targets,
    period_problems,
)

D = Decimal


def test_method_average_leaves_out_na_and_is_none_with_no_data():
    assert method_average([D("4"), None, D("3")]) == D("3.5")
    assert method_average([None, None]) is None
    assert method_average([]) is None
    assert method_average([D("0")]) == D("0")


def test_final_score_weighted_include_empty_counts_missing_as_zero():
    w = {"kra": D("60"), "competency": D("40")}
    assert final_score({"kra": D("4")}, w, ["kra", "competency"], True, 2) == D("2.40")
    # Off: the module with no data drops out and the others share its weight.
    assert final_score({"kra": D("4")}, w, ["kra", "competency"], False, 2) == D("4.00")
    assert final_score({"kra": D("5"), "competency": D("2")}, w, [], False, 2) == D("3.80")
    assert final_score({}, w, [], False, 2) == D("0.00")


def test_final_score_unweighted_and_half_up():
    assert final_score({"kra": D("3"), "goals": D("4")}, None, ["kra", "goals"], True, 1) == D(
        "3.5"
    )
    # An enabled module with no data counts as zero only when include_empty is on.
    assert final_score({"kra": D("3")}, None, ["kra", "goals"], True, 1) == D("1.5")
    assert final_score({"kra": D("3")}, None, ["kra", "goals"], False, 1) == D("3.0")
    # Counting empty modules adds them to the scored ones; it never drops a scored one.
    assert final_score({"kra": D("3"), "goals": D("5")}, None, ["kra", "pip"], True, 2) == D("2.67")
    # 2.25 -> 2.3, half-up, not banker's 2.2.
    assert final_score({"kra": D("2.25")}, None, ["kra"], False, 1) == D("2.3")
    assert final_score({}, None, [], True, 0) == D("0")


def test_band_for_is_inclusive_at_both_ends():
    bands = [{"name": "Low", "min": "0", "max": "2.49"}, {"name": "Top", "min": "2.5", "max": "5"}]
    assert band_for(D("2.49"), bands) == "Low"
    assert band_for(D("2.5"), bands) == "Top"
    assert band_for(D("5"), bands) == "Top"
    assert band_for(D("5.01"), bands) is None
    assert band_for(None, bands) is None


def test_hike_amount_and_budget_round_per_person_half_up():
    assert hike_amount(D("333333.33"), D("7.5")) == D("25000.00")
    assert hike_amount(D("100.10"), D("5")) == D("5.01")  # 5.005 -> 5.01
    total, hike, after = hike_budget([D("600000"), D("333333.33")], D("7.5"))
    assert (total, hike, after) == (D("933333.33"), D("70000.00"), D("1003333.33"))
    assert hike_budget([], D("10")) == (D("0.00"), D("0.00"), D("0.00"))


def test_normalization_targets_largest_remainder_sums_to_population():
    dist = {"Low": D("20"), "Good": D("60"), "Top": D("20")}
    assert normalization_targets(dist, 10) == {"Low": 2, "Good": 6, "Top": 2}
    # 7 people: 1.4 / 4.2 / 1.4 -> floors 1/4/1, one left goes to the largest remainder
    # (Low and Top tie at .4; the first listed wins).
    assert normalization_targets(dist, 7) == {"Low": 2, "Good": 4, "Top": 1}
    assert normalization_targets(dist, 0) == {"Low": 0, "Good": 0, "Top": 0}
    assert sum(normalization_targets({"A": D("33.33"), "B": D("66.67")}, 3).values()) == 3


def test_period_problems_name_the_period_outside():
    process = {"start": "2026-01-01", "end": "2026-12-31"}
    assert period_problems({}) == ["The process period is required."]
    assert period_problems({"process": process}) == []
    assert period_problems({"process": process, "self": None}) == []
    out = period_problems(
        {"process": process, "hike": {"start": "2026-12-01", "end": "2027-01-05"}}
    )
    assert len(out) == 1 and out[0].startswith("The salary hike period (2026-12-01 to 2027-01-05)")
    early = period_problems(
        {"process": process, "self": {"start": "2025-12-31", "end": "2026-01-10"}}
    )
    assert "self appraisal period" in early[0]
    edge = period_problems(
        {"process": process, "self": {"start": "2026-01-01", "end": "2026-12-31"}}
    )
    assert edge == []
    assert period_problems({"process": {"start": "2026-02-01", "end": "2026-01-01"}}) == [
        "The process period ends before it starts."
    ]
    backwards = period_problems(
        {"process": process, "manager": {"start": "2026-05-02", "end": "2026-05-01"}}
    )
    assert backwards == ["The manager review period ends before it starts."]
    # A one-day period is allowed, for the process and for a sub-period.
    one_day = {"start": "2026-06-30", "end": "2026-06-30"}
    assert period_problems({"process": process, "manager": one_day}) == []
    assert period_problems({"process": one_day}) == []
