from __future__ import annotations

import hmac
from typing import Annotated, Literal

from fastapi import Depends, Header, HTTPException, Query

from .. import clock, config, settings_store
from ..services.datasource import DataSource, get_source

Mode = Annotated[Literal["demo", "live"], Query(description="demo = synthetic athlete, live = locally synced Garmin data")]


def source(mode: Mode = "demo") -> DataSource:
    return get_source("demo" if config.demo_only() else mode, clock.today())


Source = Annotated[DataSource, Depends(source)]


def require_live(mode: Annotated[Literal["demo", "live"], Query()] = "live") -> None:
    if mode == "demo" or config.demo_only():
        raise HTTPException(status_code=403, detail="Demo mode is read-only.")


LiveOnly = Depends(require_live)


def require_ml_token(authorization: Annotated[str | None, Header()] = None) -> None:
    """The ML worker's bearer token (see settings_store.ml_ingest_token)."""
    token = settings_store.ml_ingest_token()
    if not token:
        raise HTTPException(status_code=503, detail="The ML token is not available yet; try again shortly.")
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.encode(), token.encode()):
        raise HTTPException(status_code=401, detail="Invalid or missing ML token.")


MLToken = Depends(require_ml_token)
