import math

import pytest

from creiq.analytics.estimates import apportioned_moe, confidence_level, median_from_bins, ratio
from creiq.analytics.trade_area import _joint_coverage, apportion, derived_metrics

EDGES = [(0, 10), (10, 20), (20, None)]


def test_median_interpolates_inside_the_median_bin():
    # 100 households; the 50th falls 30/40 of the way through the 10-20 bin.
    assert median_from_bins([20, 40, 40], EDGES) == pytest.approx(17.5)


def test_median_is_unknown_in_open_ended_bin_or_without_households():
    assert median_from_bins([10, 10, 80], EDGES) is None
    assert median_from_bins([0, 0, 0], EDGES) is None


def test_median_rejects_mismatched_bins():
    with pytest.raises(ValueError):
        median_from_bins([1, 2], EDGES)


def test_moe_is_root_sum_of_squares():
    assert apportioned_moe([3, 4]) == pytest.approx(5)
    assert apportioned_moe([]) is None


def test_ratio_guards_missing_and_zero_denominators():
    assert ratio(1, 4) == 0.25
    assert ratio(1, 0) is None
    assert ratio(None, 4) is None


@pytest.mark.parametrize(
    ("history_coverage", "parcel_coverage", "expected"),
    [
        (1, 1, 1),
        (1, 0, 0.0),
        (1, None, None),
        (0, None, 0.0),
        (0.4, 0.9, 0.4),
    ],
)
def test_joint_coverage(history_coverage, parcel_coverage, expected):
    assert _joint_coverage(history_coverage, parcel_coverage) == expected


@pytest.mark.parametrize(
    ("coverage", "partial", "population", "expected"),
    [
        (1.0, 0.1, 5000, "high"),
        (1.0, 0.4, 5000, "medium"),
        (1.0, 0.9, 5000, "low"),
        (0.5, 0.0, 5000, "low"),
        (1.0, 0.0, 0, "low"),
        (1.0, 0.0, None, "low"),
    ],
)
def test_confidence_level(coverage, partial, population, expected):
    assert confidence_level(coverage, partial, population) == expected


def _obs(geography_id, key, estimate, moe):
    return {"geography_id": geography_id, "variable_key": key, "label": key, "unit": "count",
            "estimate": estimate, "moe": moe}


def test_apportion_weights_estimates_and_moes():
    totals = apportion(
        [_obs(1, "population_total", 1000, 30), _obs(2, "population_total", 400, 80),
         _obs(1, "jobs_total", 50, None), _obs(2, "jobs_total", None, None)],
        {1: 1.0, 2: 0.5},
    )
    assert totals["population_total"]["value"] == pytest.approx(1200)
    assert totals["population_total"]["partial"] == pytest.approx(200)
    assert totals["population_total"]["moe"] == pytest.approx(math.hypot(30, 40))
    assert totals["jobs_total"]["value"] == 50
    assert totals["jobs_total"]["moe"] is None


def test_derived_metrics_are_none_when_inputs_are_missing():
    derived = derived_metrics({"households_total": {"value": 10}, "aggregate_household_income": {"value": 500}})
    assert derived["mean_household_income"] == 50
    assert derived["median_household_income_interpolated"] is None
    assert derived["owner_occupied_share"] is None
