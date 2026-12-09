"""Request bodies and the stable, small response models.

Large analytical views (today, training, recovery, journey, journal) are plain
dicts produced by ``app.services``; their shapes are documented in API_ENDPOINTS.md.
"""
from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

from .. import clock

Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=24)]


class SyncRequest(BaseModel):
    days: int = Field(default=90, ge=7, le=730)
    full: bool = False


class BackgroundSyncRequest(SyncRequest):
    steps: bool = Field(default=False, description="Also build the lifetime step history when a start date is set")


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
    sync_daily_at: str | None = Field(default=None, pattern=r"^(off|([01]\d|2[0-3]):[0-5]\d)$")
    timezone: str | None = Field(default=None, max_length=64)
    check_updates: bool | None = None
    forecasts_enabled: bool | None = None
    weather_enabled: bool | None = None
    tracks_enabled: bool | None = None
    llm_provider: Literal["ollama", "anthropic", "off"] | None = None
    ask_memory_enabled: bool | None = None
    ollama_model: str | None = Field(default=None, max_length=80, pattern=r"^[A-Za-z0-9._:/-]+$")
    anthropic_model: str | None = Field(default=None, max_length=80, pattern=r"^claude-[a-z0-9.-]+$")

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"Unknown timezone: {value}") from exc
        return value

    @field_validator("journey_start_date")
    @classmethod
    def plausible_start(cls, value: date | None) -> date | None:
        if value is not None and not (date(2005, 1, 1) <= value <= clock.today()):
            raise ValueError("journey_start_date must be between 2005-01-01 and today")
        return value


class PredictionItem(BaseModel):
    target: str = Field(pattern=r"^[a-z0-9_]{1,40}$", description="What is predicted, e.g. 'hrv_ln_rmssd'")
    target_date: date
    point: float = Field(allow_inf_nan=False)
    lo: float | None = Field(default=None, allow_inf_nan=False)
    hi: float | None = Field(default=None, allow_inf_nan=False)

    @model_validator(mode="after")
    def ordered(self) -> PredictionItem:
        if (self.lo is not None and self.lo > self.point) or (self.hi is not None and self.hi < self.point):
            raise ValueError("expected lo <= point <= hi")
        return self


class PredictionBatch(BaseModel):
    model: str = Field(pattern=r"^[a-z0-9_.-]{1,60}$")
    model_version: str = Field(min_length=1, max_length=40)
    coverage: float | None = Field(default=None, gt=0, lt=1, description="Nominal coverage of [lo, hi], e.g. 0.8")
    baseline_skill: float | None = Field(default=None, allow_inf_nan=False, description="Backtest MASE vs the naive baseline")
    predictions: list[PredictionItem] = Field(min_length=1, max_length=1000)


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


class ConnectRequest(BaseModel):
    api_key: str = Field(min_length=8, max_length=4096)


class ForecastsStatus(BaseModel):
    enabled: bool
    last_prediction_at: str | None = None  # newest prediction stored by the worker (ISO 8601, UTC)


class SettingsResponse(BaseModel):
    version: str
    live_configured: bool
    key_source: str | None = None
    sync_daily_at: str
    timezone: str
    check_updates: bool = True
    locked: dict[str, bool]
    garmin_10k_minutes: float | None = None
    journey_start_date: str | None = None
    stride_length_cm: float | None = None
    schema_version: int
    normalizer_version: int | None = None
    data_range: dict[str, str | None]
    sync: list[SyncStreamStatus]
    forecasts: ForecastsStatus
    weather_enabled: bool = False
    tracks_enabled: bool = True
    assistant: dict[str, Any] = {}
