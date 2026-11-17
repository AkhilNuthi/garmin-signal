from __future__ import annotations

from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Query

from .. import clock
from ..services.datasource import DataSource, get_source

Mode = Annotated[Literal["demo", "live"], Query(description="demo = synthetic athlete, live = locally synced Garmin data")]


def source(mode: Mode = "demo") -> DataSource:
    return get_source(mode, clock.today())


Source = Annotated[DataSource, Depends(source)]


def require_live(mode: Annotated[Literal["demo", "live"], Query()] = "live") -> None:
    if mode == "demo":
        raise HTTPException(status_code=403, detail="Demo mode is read-only.")


LiveOnly = Depends(require_live)
