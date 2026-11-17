from datetime import timedelta

from app.services.forecast import run_forecast
from tests.conftest import FROZEN_TODAY as TODAY


def test_forecast_with_sparse_history_is_withheld():
    runs = [{"sport": "Run", "start_date": TODAY.isoformat(), "distance_meters": 5000, "duration_seconds": 1500}]
    result = run_forecast(runs, [], 53, TODAY)
    assert result["available"] is False
    assert result["estimate_seconds"] is None
    assert result["garmin_seconds"] == 3180


def test_forecast_uses_race_results_and_explains_method():
    results = [
        {"event_date": (TODAY - timedelta(days=30)).isoformat(), "distance_meters": 5000, "time_seconds": 1500, "label": "5K"},
        {"event_date": (TODAY - timedelta(days=12)).isoformat(), "distance_meters": 10000, "time_seconds": 3150, "label": "10K"},
    ]
    result = run_forecast([], results, None, TODAY)
    assert result["available"] is True
    assert result["method"] == "race_results"
    assert result["evidence_count"] == 2
    assert result["low_seconds"] < result["estimate_seconds"] < result["high_seconds"]
    assert "Riegel" in result["explanation"]


def test_training_history_needs_at_least_five_valid_runs():
    runs = [{"sport": "Run", "start_date": (TODAY - timedelta(days=n)).isoformat(), "distance_meters": 5000, "duration_seconds": 1500 + n} for n in range(5)]
    assert run_forecast(runs[:4], [], None, TODAY)["available"] is False
    assert run_forecast(runs, [], None, TODAY)["available"] is True


def test_training_evidence_prefers_fastest_projected_efforts_not_shortest_runs():
    runs = [
        {"sport": "Run", "start_date": TODAY.isoformat(), "name": f"r{n}", "distance_meters": 3000, "duration_seconds": 1080}
        for n in range(5)
    ] + [{"sport": "Run", "start_date": TODAY.isoformat(), "name": "fast 10k", "distance_meters": 10000, "duration_seconds": 2700}]
    result = run_forecast(runs, [], None, TODAY)
    assert result["evidence"][0]["label"] == "fast 10k"
