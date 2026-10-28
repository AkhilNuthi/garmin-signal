from datetime import date, timedelta

from app.analytics import activity_type, normalize_activity, normalize_metric, run_forecast


def test_sport_aliases_are_normalized():
    assert activity_type({"activityType": {"typeKey": "soccer"}}) == "Football"
    assert activity_type({"activityType": {"typeKey": "badminton"}}) == "Badminton"
    assert activity_type({"activityType": {"typeKey": "running"}}) == "Run"


def test_activity_with_missing_optional_metrics_is_preserved():
    row = normalize_activity({"activityId": 12, "startTimeLocal": "2026-10-25 07:00:00", "activityType": {"typeKey": "running"}})
    assert row is not None
    assert row["distance_meters"] is None
    assert row["average_hr"] is None
    assert row["start_date"] == "2026-10-25"


def test_metric_normalization_accepts_absent_fields():
    assert normalize_metric({"calendarDate": "2026-10-25", "lastNightAvg": 49}) == {
        "metric_date": "2026-10-25", "sleep_seconds": None, "sleep_score": None,
        "hrv_ms": 49.0, "resting_hr": None, "body_battery": None, "stress": None,
        "raw": {"calendarDate": "2026-10-25", "lastNightAvg": 49},
    }


def test_forecast_with_sparse_history_is_withheld():
    runs = [{"sport": "Run", "start_date": date.today().isoformat(), "distance_meters": 5000, "duration_seconds": 1500}]
    result = run_forecast(runs, [], 53)
    assert result["available"] is False
    assert result["estimate_seconds"] is None
    assert result["garmin_seconds"] == 3180


def test_forecast_uses_race_results_and_explains_method():
    now = date.today()
    results = [
        {"event_date": (now - timedelta(days=30)).isoformat(), "distance_meters": 5000, "time_seconds": 1500, "label": "5K"},
        {"event_date": (now - timedelta(days=12)).isoformat(), "distance_meters": 10000, "time_seconds": 3150, "label": "10K"},
    ]
    result = run_forecast([], results, None)
    assert result["available"] is True
    assert result["method"] == "race_results"
    assert result["evidence_count"] == 2
    assert result["low_seconds"] < result["estimate_seconds"] < result["high_seconds"]
    assert "Riegel" in result["explanation"]


def test_training_history_needs_at_least_five_valid_runs():
    now = date.today()
    runs = [{"sport": "Run", "start_date": (now - timedelta(days=n)).isoformat(), "distance_meters": 5000, "duration_seconds": 1500 + n} for n in range(5)]
    assert run_forecast(runs[:4], [], None)["available"] is False
    assert run_forecast(runs, [], None)["available"] is True
