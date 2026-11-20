"""Daily sync scheduling: when it runs and when it stays off."""
from datetime import datetime, time, timedelta, timezone

import pytest

from app import scheduler

IST = timezone(timedelta(hours=5, minutes=30))


@pytest.mark.parametrize("now,expected", [
    (datetime(2026, 11, 20, 5, 59, tzinfo=IST), datetime(2026, 11, 20, 6, 0, tzinfo=IST)),
    (datetime(2026, 11, 20, 6, 0, tzinfo=IST), datetime(2026, 11, 21, 6, 0, tzinfo=IST)),
    (datetime(2026, 12, 31, 23, 30, tzinfo=IST), datetime(2027, 1, 1, 6, 0, tzinfo=IST)),
])
def test_next_run_is_the_next_occurrence_of_the_daily_time(now, expected):
    assert scheduler.next_run(now, time(6, 0)) == expected


def test_daily_time_defaults_to_six_and_can_be_turned_off(monkeypatch):
    monkeypatch.delenv("SYNC_DAILY_AT", raising=False)
    assert scheduler.daily_time() == time(6, 0)
    monkeypatch.setenv("SYNC_DAILY_AT", "off")
    assert scheduler.daily_time() is None
    monkeypatch.setenv("SYNC_DAILY_AT", "21:15")
    assert scheduler.daily_time() == time(21, 15)


def test_daily_time_falls_back_to_the_app_setting(monkeypatch):
    from app import repository
    from app.database import connection
    monkeypatch.delenv("SYNC_DAILY_AT", raising=False)
    with connection() as db:
        repository.set_preference(db, "sync_daily_at", "19:45")
    assert scheduler.daily_time() == time(19, 45)
    monkeypatch.setenv("SYNC_DAILY_AT", "off")  # the environment wins
    assert scheduler.daily_time() is None


def test_scheduled_sync_is_skipped_without_a_key(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("must not sync without a key")
    monkeypatch.setattr(scheduler.sync_service, "run_sync", fail)
    scheduler.sync_once()


def test_scheduled_sync_swallows_a_sync_already_running(monkeypatch):
    def busy(*args, **kwargs):
        raise scheduler.sync_service.SyncInProgress("busy")
    monkeypatch.setattr(scheduler.sync_service, "run_sync", busy)
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "secret")
    monkeypatch.setattr(scheduler, "GarminClient", lambda: None)
    scheduler.sync_once()  # must not raise: a manual sync simply wins
