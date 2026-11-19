"""Smallest-worthwhile-change thresholds for week-over-week observations (docs/methodology/observations.md)."""
from datetime import timedelta
from statistics import stdev

import pytest

from app.services.observations import observed_patterns
from tests.conftest import FROZEN_TODAY as TODAY


def day(i, **values):
    return {"metric_date": (TODAY - timedelta(days=i)).isoformat(), **values}


def rhr_pattern(daily):
    return next(p for p in observed_patterns([], daily, TODAY) if p["title"].startswith("Resting HR"))


def test_threshold_is_half_the_personal_sd_of_the_prior_60_days():
    baseline = [day(i, resting_hr=46 if i % 2 else 54) for i in range(14, 74)]
    pattern = rhr_pattern(baseline + [day(i, resting_hr=50) for i in range(14)])
    assert pattern["personal_threshold"] is True
    assert pattern["threshold"] == pytest.approx(0.5 * stdev([46, 54] * 30), abs=0.01)
    assert pattern["direction"] == "flat"


def test_change_bigger_than_swc_is_reported_with_direction():
    baseline = [day(i, resting_hr=49 if i % 2 else 51) for i in range(14, 74)]
    recent = [day(i, resting_hr=50) for i in range(7, 14)] + [day(i, resting_hr=54) for i in range(7)]
    assert rhr_pattern(baseline + recent)["direction"] == "up"


def test_short_history_uses_a_labelled_default():
    pattern = rhr_pattern([day(i, resting_hr=50) for i in range(14)])
    assert pattern["personal_threshold"] is False and "default" in pattern["detail"]
