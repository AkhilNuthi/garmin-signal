"""Single seam for "today" so services stay pure and tests can freeze time."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import config


def today() -> date:
    tz_name = config.app_timezone()
    if tz_name:
        try:
            return datetime.now(ZoneInfo(tz_name)).date()
        except ZoneInfoNotFoundError:
            pass
    return date.today()
