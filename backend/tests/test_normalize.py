from app.services import normalize as norm
from tests import fixtures as fx

EXPECTED_DAILY = {
    "sleep_seconds": 24960, "sleep_score": 76, "sleep_qualifier": "FAIR", "sleep_need_min": 540,
    "deep_s": 4200, "rem_s": 5760, "hrv_ms": 92, "hrv_weekly_avg": 86, "hrv_balanced_low": 83, "hrv_balanced_high": 97,
    "hrv_status": "BALANCED", "resting_hr": 43, "stress": 20, "stress_qualifier": "CALM", "bb_high": 82, "bb_low": 5,
    "bb_charged": 84, "bb_drained": 55, "intensity_moderate": 22, "intensity_vigorous": 61, "intensity_goal": 150,
    "calories_active": 707, "floors_up": 5, "respiration_avg": 14, "spo2_avg": 95,
}


def namespaced_day() -> dict:
    return norm.merge_sources(None, {"summary": fx.SUMMARY, "sleep": fx.SLEEP, "hrv": fx.HRV, "body_battery": fx.BODY_BATTERY, "vo2max": fx.VO2MAX})


def test_sport_aliases_are_normalized():
    assert norm.activity_type({"activityType": {"typeKey": "soccer"}}) == "Football"
    assert norm.activity_type({"activityType": {"typeKey": "badminton"}}) == "Badminton"
    assert norm.activity_type({"activityType": {"typeKey": "running"}}) == "Run"
    assert norm.activity_type({"activityType": {"typeKey": "kayaking"}}) == "Kayaking"


def test_nested_wellness_fields_are_extracted_from_namespaced_raw():
    row = norm.normalize_daily(namespaced_day(), "2026-11-01")
    for key, value in EXPECTED_DAILY.items():
        assert row[key] == value, key
    assert row["vo2max"] == 51.3


def test_legacy_flat_rows_produce_the_same_columns():
    row = norm.normalize_daily(fx.legacy_flat_day(), "2026-11-01")
    for key, value in EXPECTED_DAILY.items():
        assert row[key] == value, key


def test_weekly_hrv_average_never_stands_in_for_the_nightly_value():
    row = norm.normalize_daily({"weeklyAvg": 70, "status": "NONE"}, "2026-11-01")
    assert row["hrv_ms"] is None
    assert row["hrv_weekly_avg"] == 70
    assert row["hrv_status"] is None


def test_absent_fields_are_none_not_errors():
    row = norm.normalize_daily({"calendarDate": "2026-10-25", "lastNightAvg": 49}, "2026-10-25")
    assert row["hrv_ms"] == 49
    assert all(row[k] is None for k in ("sleep_score", "resting_hr", "stress", "bb_high", "floors_up"))


def test_step_days_come_from_summary_and_stats_feed():
    assert norm.step_day_from_daily(namespaced_day(), "2026-11-01") == {"step_date": "2026-11-01", "steps": 6413, "step_goal": 9140, "distance_m": 5518.0}
    assert norm.normalize_step_day(fx.STEPS_STATS) == {"step_date": "2026-11-01", "steps": 6413, "step_goal": 9140, "distance_m": 5518.0}
    assert norm.normalize_step_day({"calendarDate": "2026-11-01"}) is None


def test_activity_extended_fields_and_privacy_scrub():
    row = norm.normalize_activity(fx.ACTIVITY_RUN)
    assert row["start_date"] == "2026-11-01" and row["start_time_local"] == "06:12"
    assert row["training_load"] == 82.57 and row["te_label"] == "TEMPO" and row["anaerobic_te"] == 1.2
    assert [row[f"hr_zone_{n}_s"] for n in range(1, 6)] == [60, 172.8, 900, 600, 97]
    assert row["is_pr"] == 1 and row["steps"] == 4970 and row["stride_cm"] == 100.1
    assert not any(key.startswith("owner") for key in row["raw"])


def test_activity_with_missing_optional_metrics_is_preserved():
    row = norm.normalize_activity({"activityId": 12, "startTimeLocal": "2026-10-25 07:00:00", "activityType": {"typeKey": "running"}})
    assert row is not None
    assert row["distance_meters"] is None and row["average_hr"] is None and row["training_load"] is None
    assert row["is_pr"] == 0


def test_merge_keeps_sources_missing_from_a_later_sync_and_wraps_legacy():
    stored = norm.merge_sources(fx.legacy_flat_day(), {"hrv": {"calendarDate": "2026-11-01", "lastNightAvg": 70}})
    assert stored["_v"] == 2 and "_legacy" in stored
    row = norm.normalize_daily(stored, "2026-11-01")
    assert row["hrv_ms"] == 70           # fresh namespaced value wins
    assert row["sleep_score"] == 76      # legacy value still used where nothing newer exists
    again = norm.merge_sources(stored, {"summary": fx.SUMMARY})
    assert again["hrv"]["lastNightAvg"] == 70


def test_group_by_day_scrubs_identifiers():
    grouped = norm.group_by_day([fx.SUMMARY, {"no": "date"}, "junk"])
    assert list(grouped) == ["2026-11-01"]
    assert "userProfilePK" not in grouped["2026-11-01"]
