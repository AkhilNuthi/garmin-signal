"""Single seam for "today" so services stay pure and tests can freeze time."""
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import settings_store


def now() -> datetime:
    """Timezone-aware current time in APP_TIMEZONE (the machine's local zone when unset)."""
    tz_name = settings_store.app_timezone()
    if tz_name:
        try:
            return datetime.now(ZoneInfo(tz_name))
        except ZoneInfoNotFoundError:
            pass
    return datetime.now().astimezone()


def today() -> date:
    tz_name = settings_store.app_timezone()
    if tz_name:
        try:
            return datetime.now(ZoneInfo(tz_name)).date()
        except ZoneInfoNotFoundError:
            pass
    return date.today()
