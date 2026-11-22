import random
from datetime import date, timedelta

import pytest
import requests

from app import repository, settings_store
from app.database import connection
from app.services import sync, weather

TODAY = date(2026, 11, 17)


def _hourly(day: str, temps: dict[int, tuple[float, float]]):
    return weather.index_hourly({"obs_date": day, "hour": h, "temp_c": t, "dew_point_c": d, "rh": 60, "apparent_c": t}
                                for h, (t, d) in temps.items())


def test_heat_penalty_is_zero_when_cool_and_grows_with_heat():
    assert weather.heat_penalty_pct(10, 0) == 0.0                     # 50 + 32 = 82 °F
    assert 2.0 <= weather.heat_penalty_pct(21.1, 16.7) <= 2.3         # 70 + 62 ≈ 132 °F
    assert weather.heat_penalty_pct(32, 26) > weather.heat_penalty_pct(28, 22)


def test_heat_penalty_follows_the_chart_band_edges():
    def at(total_f: float) -> float:
        half_c = (total_f / 2 - 32) * 5 / 9  # equal temperature and dew point summing to total_f
        return weather.heat_penalty_pct(half_c, half_c)

    assert at(100) == 0.0 and at(150) == 4.5 and at(180) == 10.0
    assert at(125) == pytest.approx(1.5, abs=0.05)
    assert at(240) == 15.0 and weather.heat_penalty_pct(None, 10) is None


def test_conditions_average_the_hours_the_workout_covered():
    hourly = _hourly("2026-11-10", {6: (20, 15), 7: (22, 17), 8: (30, 25)})
    run = {"start_date": "2026-11-10", "start_time_local": "06:15", "duration_seconds": 3600, "sport": "Run", "name": "Morning run"}
    assert weather.activity_conditions(run, hourly) == {"temp_c": 21.0, "dew_point_c": 16.0, "rh": 60.0, "apparent_c": 21.0}


@pytest.mark.parametrize("activity", [
    {"sport": "Strength", "name": "Gym"},
    {"sport": "Run", "name": "Treadmill intervals"},
    {"sport": "Racquet", "name": "Badminton"},
])
def test_indoor_workouts_get_no_conditions(activity):
    hourly = _hourly("2026-11-10", {6: (20, 15)})
    full = {"start_date": "2026-11-10", "start_time_local": "06:00", "duration_seconds": 1800, **activity}
    assert weather.activity_conditions(full, hourly) is None


def _runs(n: int, effect_per_5c: float, seed: int = 3):
    """Synthetic runs whose efficiency drops by ``effect_per_5c`` % per +5 °C dew point."""
    rng = random.Random(seed)
    points = []
    for i in range(n):
        dew = rng.uniform(5, 25)
        ef = 1.6 * (1 + effect_per_5c / 100 * (dew - 15) / 5) * rng.gauss(1, 0.01)
        points.append({"date": (TODAY - timedelta(days=2 * (n - i))).isoformat(), "ef": ef, "dew_point_c": dew, "temp_c": dew + 6})
    return points


def test_sensitivity_recovers_a_planted_effect():
    result = weather.heat_sensitivity(_runs(60, -3.0))
    assert result["status"] == "estimated"
    lo, hi = result["ci95"]
    assert lo <= -3.0 <= hi and hi < 0


def test_sensitivity_needs_enough_runs():
    result = weather.heat_sensitivity(_runs(10, -3.0))
    assert result["status"] == "not_enough_evidence" and result["n"] == 10


def test_sensitivity_says_no_evidence_when_there_is_no_effect():
    assert weather.heat_sensitivity(_runs(40, 0.0, seed=11))["status"] == "not_enough_evidence"


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


def test_fetch_rounds_the_location_and_splits_archive_from_recent_days():
    calls = []

    def get(url, params, timeout, headers):
        calls.append((url, params))
        return FakeResponse({"hourly": {"time": [f"{params['start_date']}T07:00"], "temperature_2m": [21.5],
                                        "dew_point_2m": [15.0], "relative_humidity_2m": [70], "apparent_temperature": [22.0]}})

    rows = weather.fetch(12.97194, 77.59369, TODAY - timedelta(days=20), TODAY, today=TODAY, get=get)
    assert {(p["latitude"], p["longitude"]) for _, p in calls} == {(12.97, 77.59)}
    assert [u for u, _ in calls] == [weather.ARCHIVE_URL, weather.FORECAST_URL]
    assert rows[0] == {"obs_date": (TODAY - timedelta(days=20)).isoformat(), "hour": 7, "temp_c": 21.5, "dew_point_c": 15.0,
                       "rh": 70, "apparent_c": 22.0}


def test_fetch_failure_raises_weather_error():
    def get(*args, **kwargs):
        raise requests.ConnectionError("offline")

    with pytest.raises(weather.WeatherError):
        weather.fetch(1, 2, TODAY - timedelta(days=2), TODAY, today=TODAY, get=get)


def _enable_weather_with_home():
    with connection() as db:
        repository.set_preference(db, "weather_enabled", True)
        repository.set_home(db, {"name": "Testville", "lat": 12.97, "lon": 77.59, "levels": {"city": None, "state": None, "country": None}})


def test_weather_sync_is_skipped_when_off():
    assert sync.sync_weather(TODAY) is None


def test_weather_sync_stores_rows():
    _enable_weather_with_home()

    def get(url, params, timeout, headers):
        return FakeResponse({"hourly": {"time": [f"{params['end_date']}T06:00"], "temperature_2m": [20.0], "dew_point_2m": [12.0],
                                        "relative_humidity_2m": [60], "apparent_temperature": [20.0]}})

    report = sync.sync_weather(TODAY, get=get)
    assert report.error is None and report.rows >= 1
    with connection() as db:
        assert repository.last_weather_date(db) is not None


def test_weather_sync_failure_never_raises():
    _enable_weather_with_home()

    def get(*args, **kwargs):
        raise requests.Timeout("slow")

    report = sync.sync_weather(TODAY, get=get)
    assert report.error and report.skipped_sources == ["weather"]


def test_weather_endpoint_works_in_both_modes(client, frozen_today):
    demo = client.get("/api/weather/activities?mode=demo&days=60").json()
    assert demo["enabled"] and demo["activities"] and demo["activities"][0]["conditions"]
    assert demo["sensitivity"]["status"] == "estimated"
    live = client.get("/api/weather/activities?mode=live").json()
    assert live["enabled"] is False and live["activities"] == [] and live["has_home"] is False


def test_preference_switches_weather_on(client):
    assert client.put("/api/preferences", json={"weather_enabled": True}).json()["weather_enabled"] is True
    assert settings_store.weather_enabled()
