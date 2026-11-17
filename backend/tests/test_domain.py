"""Pure domain services: journey, training load, readiness, streaks and the journal month."""
from datetime import date, timedelta

import pytest

from app.services import achievements, journal, journey, recovery, training
from tests.conftest import FROZEN_TODAY as TODAY


def step_days(n, steps=10_000, distance=None, goal=9_000, end=TODAY):
    return [{"step_date": (end - timedelta(days=i)).isoformat(), "steps": steps, "step_goal": goal,
             "distance_m": distance} for i in range(n)]


# --- journey ----------------------------------------------------------------------------------

def test_journey_milestones_unlock_on_the_day_they_are_crossed():
    days = step_days(150)  # 1.5M steps
    view = journey.journey_view(days, [], {"journey_start_date": days[-1]["step_date"]}, today=TODAY)
    first, second = view["milestones"][:2]
    assert first["name"] == "First million" and first["reached_on"] == days[-100]["step_date"]
    assert second["reached_on"] is None and second["remaining_steps"] == 3_500_000
    assert second["eta"] == (TODAY + timedelta(days=351)).isoformat()
    assert view["next_milestone"]["id"] == "city_explorer"
    assert view["earth"]["progress"] == pytest.approx(1_500_000 / 50_000_000)


def test_journey_distance_prefers_measured_then_own_stride():
    measured = step_days(10, steps=10_000, distance=8_000)
    unmeasured = step_days(5, steps=10_000, end=TODAY - timedelta(days=10))
    view = journey.journey_view(measured + unmeasured, [], {}, today=TODAY)
    assert view["totals"]["stride_source"] == "measured" and view["totals"]["stride_m"] == 0.8
    assert view["totals"]["distance_m"] == 15 * 8_000
    assert view["coverage"]["days_estimated"] == 5


def test_journey_stride_preference_overrides_and_floors_climb_everest():
    daily = [{"metric_date": (TODAY - timedelta(days=i)).isoformat(), "floors_up": 30} for i in range(100)]
    start = (TODAY - timedelta(days=99)).isoformat()
    view = journey.journey_view(step_days(3), daily, {"stride_length_cm": 70, "journey_start_date": start}, today=TODAY)
    assert view["totals"]["stride_source"] == "preference" and view["totals"]["distance_m"] == 21_000
    assert view["everest"]["meters"] == 9_000 and view["everest"]["everests"] > 1


def test_empty_journey_is_well_formed():
    view = journey.journey_view([], [], {}, today=TODAY)
    assert view["totals"]["steps"] == 0 and view["start_date"] is None and view["next_milestone"]["id"] == "first_million"
    assert view["next_milestone"]["eta"] is None


# --- training ---------------------------------------------------------------------------------

def run(day_offset, load=None, hr=150, seconds=3600, sport="Run"):
    return {"activity_id": f"a{day_offset}{sport}", "start_date": (TODAY - timedelta(days=day_offset)).isoformat(), "sport": sport,
            "name": "x", "duration_seconds": seconds, "distance_meters": 10_000, "average_hr": hr, "training_load": load,
            **{f"hr_zone_{n}_s": 60.0 * n for n in range(1, 6)}}


def test_acwr_matches_hand_computation():
    acts = [run(i, load=100) for i in range(28)]  # 100/day for 4 weeks
    acts += [run(i, load=100, sport="Football") for i in range(3)]  # +300 in the acute week
    series = training.load_series(acts, TODAY - timedelta(days=6), TODAY, factor=2.5)
    assert series["acwr"]["acute"] == 1000 and series["acwr"]["chronic"] == 775
    assert series["acwr"]["ratio"] == pytest.approx(1.29, abs=0.01)
    assert series["acwr"]["band"] == "optimal"


def test_acwr_needs_28_days_of_history():
    series = training.load_series([run(i, load=50) for i in range(10)], TODAY - timedelta(days=6), TODAY, factor=2.5)
    assert series["acwr"]["available"] is False and series["acwr"]["ratio"] is None


def test_proxy_is_calibrated_onto_garmin_scale():
    acts = [run(i, load=180) for i in range(5)]  # proxy = 60 * 0.9 = 54 → factor 3.33
    assert training.proxy_factor(acts) == pytest.approx(180 / 54)
    load, source = training.activity_load(run(0, load=None), training.proxy_factor(acts))
    assert source == "estimated" and load == pytest.approx(180)


def test_training_view_aggregates_zones_sports_and_records():
    acts = [run(i, load=80) for i in range(0, 14, 2)] + [run(1, load=60, sport="Badminton")]
    view = training.training_view(acts, [], [], {}, days=14, sport=None, today=TODAY)
    assert view["kpis"]["sessions"] == 8
    assert view["zones"]["total_s"] == [480, 960, 1440, 1920, 2400]
    assert {s["sport"] for s in view["sports"]} == {"Run", "Badminton"}
    assert any(r["id"] == "longest_run" for r in view["records"])
    assert all(w["week"] <= TODAY.isoformat() for w in view["weekly"])


# --- recovery ---------------------------------------------------------------------------------

def wellness(i, **overrides):
    return {"metric_date": (TODAY - timedelta(days=i)).isoformat(), "hrv_ms": 60, "hrv_balanced_low": 50, "hrv_balanced_high": 70,
            "sleep_score": 80, "resting_hr": 50, "bb_high": 90, **overrides}


def test_readiness_scores_components_at_their_boundaries():
    history = [wellness(i) for i in range(1, 20)]
    best = recovery.readiness(wellness(0, hrv_ms=60, resting_hr=50), history)
    assert {c["key"]: c["score"] for c in best["components"]} == {"hrv": 100, "sleep": 80, "resting_hr": 100, "body_battery": 90}
    worst = recovery.readiness(wellness(0, hrv_ms=40, resting_hr=57, sleep_score=10, bb_high=5), history)
    assert all(c["score"] == 20 for c in worst["components"])
    assert worst["label"] == "Go easy" and best["label"] == "Ready"


def test_readiness_renormalises_missing_components_and_needs_two():
    partial = recovery.readiness({"metric_date": TODAY.isoformat(), "sleep_score": 70, "bb_high": 50}, [])
    assert partial["score"] == round((70 * 0.30 + 50 * 0.15) / 0.45)
    assert sum(c["weight"] for c in partial["components"]) == pytest.approx(1, abs=0.02)
    assert recovery.readiness({"metric_date": TODAY.isoformat(), "sleep_score": 70}, []) is None


def test_rhr_baseline_excludes_the_day_itself():
    history = [wellness(i, resting_hr=50) for i in range(1, 10)] + [wellness(0, resting_hr=90)]
    result = recovery.readiness(history[-1], history)
    rhr = next(c for c in result["components"] if c["key"] == "resting_hr")
    assert "50 bpm" in rhr["reference"] and rhr["score"] == 20


# --- achievements ------------------------------------------------------------------------------

def test_streak_counts_today_only_as_an_extension():
    dates = {(TODAY - timedelta(days=i)).isoformat() for i in (1, 2, 3, 6, 7)}
    assert achievements.streak(dates, TODAY) == {"current": 3, "longest": 3}
    assert achievements.streak(dates | {TODAY.isoformat()}, TODAY)["current"] == 4
    assert achievements.streak({(TODAY - timedelta(days=2)).isoformat()}, TODAY)["current"] == 0


def test_badges_report_progress_and_dates():
    acts = [run(5, load=50) | {"distance_meters": 10_500, "start_time_local": "05:40"}]
    view = achievements.achievements_view(acts, step_days(10), [], [], today=TODAY)
    badges = {b["id"]: b for b in view["badges"]}
    assert badges["first_10k"]["earned_on"] == acts[0]["start_date"]
    assert badges["early_bird"]["earned"] and not badges["night_owl"]["earned"]
    assert badges["goal_streak_7"]["earned"] and badges["goal_streak_30"]["progress"] == pytest.approx(10 / 30, abs=0.001)
    assert view["streaks"]["step_goal"]["current"] == 10


# --- journal ----------------------------------------------------------------------------------

@pytest.mark.parametrize("month,visible,length", [("2028-02", 0, 29), ("2026-10", 31, 31), ("2026-11", 17, 30), ("2026-12", 0, 31)])
def test_month_view_covers_the_month_up_to_today(month, visible, length):
    view = journal.month_view(month, [], [], [], [], today=TODAY)
    assert len(view["days"]) == visible and view["days_in_month"] == length
    assert view["first_weekday"] == date.fromisoformat(f"{month}-01").weekday()


def test_month_view_aggregates_activities_steps_and_entries():
    acts = [run(0, load=80), run(0, load=40, sport="Badminton"), run(3, load=70)]
    entries = [{"date": TODAY.isoformat(), "mood": 4, "energy": 3, "note": "good", "tags": ["race"]}]
    view = journal.month_view("2026-11", acts, [], step_days(5), entries, today=TODAY)
    today_cell = view["days"][-1]
    assert sorted(a["sport"] for a in today_cell["activities"]) == ["Badminton", "Run"]
    assert today_cell["load"] == 120 and today_cell["step_goal_met"] is True
    assert today_cell["entry"] == {"mood": 4, "energy": 3, "tags": ["race"], "has_note": True}
    assert view["summary"]["sessions"] == 3 and view["summary"]["active_days"] == 2 and view["summary"]["entries"] == 1
