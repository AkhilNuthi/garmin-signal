"""Small date and statistics helpers shared by the domain services."""
from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import date, timedelta
from statistics import median
from typing import Any


def iso(day: date) -> str:
    return day.isoformat()


def parse(day: str) -> date:
    return date.fromisoformat(day[:10])


def days_between(start: date, end: date) -> Iterator[date]:
    for n in range((end - start).days + 1):
        yield start + timedelta(days=n)


def week_start(day: date) -> date:
    """Monday of the ISO week containing ``day``."""
    return day - timedelta(days=day.weekday())


def mean(values: Iterable[float | None]) -> float | None:
    items = [v for v in values if v is not None]
    return sum(items) / len(items) if items else None


def median_or_none(values: Iterable[float | None]) -> float | None:
    items = [v for v in values if v is not None]
    return median(items) if items else None


def index_by(rows: Iterable[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    return {row[key]: row for row in rows}


def round_or_none(value: float | None, digits: int = 1) -> float | None:
    return round(value, digits) if value is not None else None


def downsample(points: list[Any], limit: int) -> list[Any]:
    """Evenly thin a series to at most ``limit`` points, always keeping the last one."""
    if len(points) <= limit:
        return points
    step = len(points) / (limit - 1)
    picked = [points[int(i * step)] for i in range(limit - 1)]
    return picked + [points[-1]]
