"""Golden values for readiness v2 (docs/methodology/readiness.md)."""
import math
from datetime import timedelta
from statistics import mean, stdev

import pytest

from app.services import recovery
from tests.conftest import FROZEN_TODAY as TODAY


def day(i, **values):
    return {"metric_date": (TODAY - timedelta(days=i)).isoformat(), **values}


def alternating_baseline(key, a, b, start=7, days=60):
    """60 baseline days before the 7-day rolling window, alternating between two values."""
    return [day(i, **{key: a if i % 2 else b}) for i in range(start, start + days)]


def ln_stats(values):
    logs = [math.log(v) for v in values]
    return mean(logs), stdev(logs)


def component(result, key):
    return next(c for c in result["components"] if c["key"] == key)


def test_hrv_seven_day_ln_rmssd_inside_the_swc_band_scores_full_marks():
    history = alternating_baseline("hrv_ms", 50, 70)
    centre, _ = ln_stats([r["hrv_ms"] for r in history])
    typical = math.exp(centre)
    recent = [day(i, hrv_ms=typical) for i in range(0, 7)]
    result = recovery.readiness(recent[0] | {"sleep_score": 80}, history + recent)
    hrv = component(result, "hrv")
    assert hrv["status"] == "normal" and hrv["score"] == 100 and hrv["z"] == pytest.approx(0, abs=0.05)


def test_hrv_score_ramps_linearly_between_half_and_two_sd_below_baseline():
    # Rolling mean 1.25 SD below the ln baseline: halfway along the −0.5…−2 SD ramp → 20 + 0.5·80 = 60.
    history = alternating_baseline("hrv_ms", 50, 70)
    centre, sd = ln_stats([r["hrv_ms"] for r in history])
    low = math.exp(centre - 1.25 * sd)
    recent = [day(i, hrv_ms=low) for i in range(0, 7)]
    hrv = component(recovery.readiness(recent[0] | {"sleep_score": 80}, history + recent), "hrv")
    assert hrv["status"] == "low" and hrv["score"] == 60


def test_hrv_needs_three_nights_in_the_rolling_window():
    history = alternating_baseline("hrv_ms", 50, 70)
    result = recovery.readiness(day(0, hrv_ms=60, sleep_score=80, bb_high=80), history)
    assert all(c["key"] != "hrv" for c in result["components"])


def test_hrv_falls_back_to_garmin_balanced_range_without_own_baseline():
    recent = [day(i, hrv_ms=45, hrv_balanced_low=50, hrv_balanced_high=70) for i in range(0, 7)]
    hrv = component(recovery.readiness(recent[0] | {"sleep_score": 80}, recent), "hrv")
    # 45 / 50 = 0.9 on the 0.85…1.0 ramp → 20 + (0.05 / 0.15)·80 ≈ 47
    assert "Garmin" in hrv["reference"] and hrv["score"] == 47 and hrv["status"] == "low"


def test_resting_hr_one_and_a_quarter_sd_above_baseline_scores_sixty():
    history = alternating_baseline("resting_hr", 48, 52, start=1)
    values = [r["resting_hr"] for r in history]
    raised = mean(values) + 1.25 * stdev(values)
    rhr = component(recovery.readiness(day(0, resting_hr=raised, sleep_score=80), history), "resting_hr")
    assert rhr["status"] == "high" and rhr["score"] == 60


def test_sleep_duration_is_scored_against_garmin_need_then_the_seven_hour_minimum():
    with_need = recovery.readiness(day(0, sleep_seconds=6 * 3600, sleep_need_min=480, sleep_score=70), [])
    # 6 h / 8 h = 0.75 on the 0.7…1.0 ramp → 20 + (0.05 / 0.3)·80 ≈ 33
    assert component(with_need, "sleep_duration")["score"] == 33
    without = recovery.readiness(day(0, sleep_seconds=7 * 3600, sleep_score=70), [])
    assert component(without, "sleep_duration")["score"] == 100
    assert "AASM" in component(without, "sleep_duration")["reference"]


def test_readiness_is_labelled_as_a_heuristic_with_its_sources():
    result = recovery.readiness(day(0, sleep_score=70, bb_high=60), [])
    assert result["methodology"]["grade"] == "H"
    assert any("Plews" in ref for ref in result["methodology"]["refs"])
