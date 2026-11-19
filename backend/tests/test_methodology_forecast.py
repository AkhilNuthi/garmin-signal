"""Golden values for the 10K forecast (docs/methodology/race-forecast.md)."""
from datetime import timedelta

import pytest

from app.services import forecast
from tests.conftest import FROZEN_TODAY as TODAY


def result(days_ago, distance, seconds):
    return {"event_date": (TODAY - timedelta(days=days_ago)).isoformat(), "distance_meters": distance, "time_seconds": seconds}


def test_riegel_worked_example():
    # 5K in 20:00 → 10K = 1200·2^1.06 ≈ 41:42 (Riegel 1981)
    assert round(forecast.riegel(1200, 5000)) == 2502


@pytest.mark.parametrize("vdot,distance,published", [
    # Daniels' Running Formula VDOT tables
    (40, 5000, 24 * 60 + 8), (40, 10000, 50 * 60 + 3),
    (50, 5000, 19 * 60 + 57), (50, 10000, 41 * 60 + 21),
    (60, 5000, 17 * 60 + 3), (60, 10000, 35 * 60 + 22),
])
def test_daniels_gilbert_reproduces_published_vdot_tables(vdot, distance, published):
    assert forecast.daniels_time(vdot, distance) == pytest.approx(published, abs=3)


def test_personal_exponent_is_fitted_from_two_distances():
    view = forecast.run_forecast([], [result(30, 5000, 1200), result(10, 10000, 2520)], None, TODAY)
    assert view["exponent_source"] == "personal"
    assert view["exponent"] == pytest.approx(1.070, abs=0.001)  # log2(2520 / 1200)
    assert view["estimate_seconds"] == 2520


def test_personal_exponent_is_clamped_to_a_plausible_range():
    assert forecast.fit_exponent([(5000, 1200), (10000, 3000)]) == forecast.EXPONENT_RANGE[1]


def test_results_at_one_distance_keep_riegels_exponent():
    view = forecast.run_forecast([], [result(30, 5000, 1200), result(10, 5000, 1180)], None, TODAY)
    assert view["exponent_source"] == "riegel" and view["exponent"] == 1.06


def test_three_results_give_a_backtested_band():
    results = [result(60, 5000, 1200), result(30, 10000, 2500), result(10, 21097, 5600)]
    view = forecast.run_forecast([], results, None, TODAY)
    assert view["band_source"] == "backtest"
    exponent = forecast.fit_exponent([(r["distance_meters"], r["time_seconds"]) for r in results])
    worst = max(forecast.leave_one_out_errors([(r["distance_meters"], r["time_seconds"]) for r in results], exponent))
    expected = max(0.03, min(0.2, worst))
    assert view["high_seconds"] == round(view["estimate_seconds"] * (1 + expected)) or \
        abs(view["high_seconds"] - view["estimate_seconds"] * (1 + expected)) <= 1


def test_vo2max_cross_check_reports_agreement():
    view = forecast.run_forecast([], [result(30, 10000, 2481)], None, TODAY, vo2max=50)
    assert view["vo2max_check"]["seconds"] == pytest.approx(2481, abs=3)
    assert view["vo2max_check"]["agrees"] is True
