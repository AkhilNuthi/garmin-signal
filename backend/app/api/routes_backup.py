"""Download a backup of the local database and restore one (always live data, never the demo athlete)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from .. import clock, database, scheduler
from ..services import backup
from ..services import sync as sync_service

router = APIRouter(prefix="/api", tags=["backup"])

MAX_RESTORE_BYTES = 512 * 1024 * 1024


@router.get("/backup")
def download_backup() -> FileResponse:
    path = backup.create_backup()
    return FileResponse(path, media_type="application/vnd.sqlite3", filename=f"garmin-signal-backup-{clock.today():%Y-%m-%d}.sqlite3",
                        background=BackgroundTask(path.unlink, missing_ok=True))


@router.post("/restore")
async def restore_backup(request: Request) -> dict[str, Any]:
    """Body: the backup file itself (``application/octet-stream``)."""
    too_large = HTTPException(status_code=413, detail="That file is too large to be a Signal backup (limit 512 MB).")
    if int(request.headers.get("content-length") or 0) > MAX_RESTORE_BYTES:
        raise too_large
    # Same directory as the database, so the final swap is an atomic rename on one filesystem.
    database.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    upload = database.DB_PATH.parent / f".restore-{uuid.uuid4().hex}.sqlite3"
    try:
        size = 0
        with upload.open("wb") as handle:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_RESTORE_BYTES:
                    raise too_large
                handle.write(chunk)
        if size == 0:
            raise HTTPException(status_code=400, detail="Choose a backup file to restore.")
        summary = await run_in_threadpool(backup.restore_backup, upload)
    except backup.InvalidBackup as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except sync_service.SyncInProgress as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=503, detail="The database is busy. Wait a moment and try again.") from exc
    finally:
        upload.unlink(missing_ok=True)
    scheduler.reschedule()  # the restored data may carry another sync time or timezone
    return summary
