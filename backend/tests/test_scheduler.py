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


@pytest.mark.parametrize("key,at", [("", "06:00"), ("secret", "off"), ("secret", "6 am")])
def test_scheduler_stays_off_without_key_when_disabled_or_misconfigured(monkeypatch, key, at):
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", key)
    monkeypatch.setenv("SYNC_DAILY_AT", at)
    assert scheduler.start() is None


def test_scheduled_sync_swallows_a_sync_already_running(monkeypatch):
    def busy(*args, **kwargs):
        raise scheduler.sync_service.SyncInProgress("busy")
    monkeypatch.setattr(scheduler.sync_service, "run_sync", busy)
    monkeypatch.setattr(scheduler, "GarminClient", lambda: None)
    scheduler.sync_once()  # must not raise: a manual sync simply wins
