"""Request bodies and the stable, small response models.

Large analytical views (today, training, recovery, journey, journal) are plain
dicts produced by ``app.services``; their shapes are documented in API_ENDPOINTS.md.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from .. import clock

Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]


class SyncRequest(BaseModel):
    days: int = Field(default=90, ge=7, le=730)
    full: bool = False


class StepsBackfillRequest(BaseModel):
    start_date: date | None = None


class NoteRequest(BaseModel):
    rpe: int = Field(ge=1, le=10)
    note: str = Field(default="", max_length=500)


class ResultRequest(BaseModel):
    event_date: date
    distance_meters: float = Field(gt=0)
    time_seconds: float = Field(gt=0)
    label: str = Field(default="Race or time trial", max_length=80)


class PreferencesPatch(BaseModel):
    """Partial update: only fields present in the request are changed; ``null`` clears a value."""

    garmin_10k_minutes: float | None = Field(default=None, gt=0, le=600)
    journey_start_date: date | None = None
    stride_length_cm: float | None = Field(default=None, ge=30, le=200)

    @field_validator("journey_start_date")
    @classmethod
    def plausible_start(cls, value: date | None) -> date | None:
        if value is not None and not (date(2005, 1, 1) <= value <= clock.today()):
            raise ValueError("journey_start_date must be between 2005-01-01 and today")
        return value


class HomeRequest(BaseModel):
    query: str = Field(min_length=2, max_length=120, description="City or town, e.g. 'Bengaluru' or 'Bengaluru, India'")

    @field_validator("query")
    @classmethod
    def trimmed(cls, value: str) -> str:
        value = " ".join(value.split())
        if len(value) < 2:
            raise ValueError("query must have at least 2 characters")
        return value


class JournalEntryRequest(BaseModel):
    mood: int | None = Field(default=None, ge=1, le=5)
    energy: int | None = Field(default=None, ge=1, le=5)
    note: str = Field(default="", max_length=2000)
    tags: list[Tag] = Field(default_factory=list, max_length=8)


class JournalEntry(BaseModel):
    date: str
    mood: int | None
    energy: int | None
    note: str
    tags: list[str]
    updated_at: str | None = None


class SyncStreamStatus(BaseModel):
    stream: str
    last_synced_date: str | None = None
    last_success_at: str | None = None
    last_error: str | None = None
    last_rows: int | None = None


class SettingsResponse(BaseModel):
    version: str
    live_configured: bool
    garmin_10k_minutes: float | None = None
    journey_start_date: str | None = None
    stride_length_cm: float | None = None
    schema_version: int
    normalizer_version: int | None = None
    data_range: dict[str, str | None]
    sync: list[SyncStreamStatus]
