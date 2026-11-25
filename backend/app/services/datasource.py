"""Read access to either the synthetic demo athlete or the locally synced Garmin data.

Routes depend on this interface instead of branching on ``mode`` everywhere.
"""
from __future__ import annotations

from datetime import date
from functools import lru_cache
from typing import Any, Protocol

from .. import demo, repository
from ..database import connection


class DataSource(Protocol):
    readonly: bool

    def activities(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]: ...
    def daily(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]: ...
    def step_days(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]: ...
    def entries(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]: ...
    def notes(self) -> dict[str, dict[str, Any]]: ...
    def results(self) -> list[dict[str, Any]]: ...
    def preferences(self) -> dict[str, Any]: ...
    def home(self, outlines: bool = False) -> dict[str, Any] | None: ...
    def weather(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]: ...
    def tracks(self) -> list[dict[str, Any]]: ...
    def explorer(self) -> dict[str, Any]: ...
    def privacy_zones(self) -> list[dict[str, Any]]: ...


class LiveSource:
    readonly = False

    def activities(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_activities(db, start, end)

    def daily(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_daily(db, start, end)

    def step_days(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_step_days(db, start, end)

    def entries(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_journal_entries(db, start, end)

    def notes(self) -> dict[str, dict[str, Any]]:
        with connection() as db:
            return repository.list_notes(db)

    def results(self) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_results(db)

    def preferences(self) -> dict[str, Any]:
        with connection() as db:
            return repository.get_preferences(db)

    def home(self, outlines: bool = False) -> dict[str, Any] | None:
        with connection() as db:
            return repository.get_home(db, outlines=outlines)

    def weather(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_weather(db, start, end)

    def tracks(self) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_tracks(db)

    def explorer(self) -> dict[str, Any]:
        with connection() as db:
            return repository.get_explorer(db)

    def privacy_zones(self) -> list[dict[str, Any]]:
        with connection() as db:
            return repository.list_privacy_zones(db)


def _between(rows: list[dict[str, Any]], key: str, start: str | None, end: str | None) -> list[dict[str, Any]]:
    return [r for r in rows if (start is None or r[key] >= start) and (end is None or r[key] <= end)]


class DemoSource:
    readonly = True

    def __init__(self, today: date):
        self._data = demo.dataset(today)
        self._today = today

    def activities(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return sorted(_between(self._data.activities, "start_date", start, end), key=lambda a: a["start_date"], reverse=True)

    def daily(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return _between(self._data.daily, "metric_date", start, end)

    def step_days(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return _between(self._data.step_days, "step_date", start, end)

    def entries(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return _between(self._data.entries, "date", start, end)

    def notes(self) -> dict[str, dict[str, Any]]:
        return {}

    def results(self) -> list[dict[str, Any]]:
        return list(self._data.results)

    def preferences(self) -> dict[str, Any]:
        return dict(self._data.preferences)

    def home(self, outlines: bool = False) -> dict[str, Any] | None:
        return None  # the synthetic athlete has no home; the Expedition falls back to generic landmarks

    def weather(self, start: str | None = None, end: str | None = None) -> list[dict[str, Any]]:
        return _between(self._data.weather, "obs_date", start, end)

    def tracks(self) -> list[dict[str, Any]]:
        return list(demo.tracks(self._today))

    def explorer(self) -> dict[str, Any]:
        return _demo_explorer(self._today)

    def privacy_zones(self) -> list[dict[str, Any]]:
        return []


@lru_cache(maxsize=2)
def _demo_explorer(today: date) -> dict[str, Any]:
    from . import explorer

    return explorer.build(list(demo.tracks(today)))


def get_source(mode: str, today: date) -> DataSource:
    return DemoSource(today) if mode == "demo" else LiveSource()
