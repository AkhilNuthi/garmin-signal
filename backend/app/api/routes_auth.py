"""Optional local password. See app.auth for the design."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import auth, settings_store
from ..database import connection
from ..observability import logger

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginRequest(BaseModel):
    password: str = Field(max_length=1024)


class PasswordChange(BaseModel):
    current_password: str | None = Field(default=None, max_length=1024)
    new_password: str = Field(min_length=auth.MIN_PASSWORD_LENGTH, max_length=1024)


class PasswordRemove(BaseModel):
    current_password: str = Field(max_length=1024)


def _status(enabled: bool, authenticated: bool) -> dict[str, bool]:
    return {"enabled": enabled, "authenticated": authenticated}


def _set_cookie(response: Response, stored_hash: str) -> None:
    response.set_cookie(auth.COOKIE_NAME, auth.new_session(stored_hash), max_age=auth.SESSION_SECONDS,
                        httponly=True, samesite="strict", secure=False, path="/")


def _clear_cookie(response: Response) -> None:
    response.delete_cookie(auth.COOKIE_NAME, httponly=True, samesite="strict", secure=False, path="/")


def _check_password(password: str, stored: str, status_code: int, detail: str) -> None:
    """Verify with exponential backoff after repeated failures (429 while locked)."""
    wait = auth.throttle.retry_after()
    if wait:
        raise HTTPException(status_code=429, headers={"Retry-After": str(wait)},
                            detail=f"Too many wrong attempts. Try again in {_wait_text(wait)}.")
    if not auth.verify_password(password, stored):
        auth.throttle.failed()
        logger.warning("wrong app password")
        raise HTTPException(status_code=status_code, detail=detail)
    auth.throttle.reset()


def _wait_text(seconds: int) -> str:
    if seconds < 60:
        return f"{seconds} seconds"
    minutes = -(-seconds // 60)
    return "1 minute" if minutes == 1 else f"{minutes} minutes"


@router.get("/status")
def status(request: Request) -> dict[str, bool]:
    """``authenticated`` is true when no password is set or this browser is signed in."""
    return _status(bool(settings_store.password_hash()), auth.authenticated(request))


@router.post("/login")
def login(payload: LoginRequest, response: Response) -> dict[str, bool]:
    stored = settings_store.password_hash()
    if not stored:
        raise HTTPException(status_code=409, detail="No password is set.")
    _check_password(payload.password, stored, 401, "That password isn't right.")
    _set_cookie(response, stored)
    return _status(True, True)


@router.post("/logout")
def logout(response: Response) -> dict[str, bool]:
    _clear_cookie(response)
    return _status(bool(settings_store.password_hash()), False)


@router.put("/password")
def set_password(payload: PasswordChange, response: Response) -> dict[str, bool]:
    """Set a password, or change it (the current one is then required). Signs out every other browser."""
    stored = settings_store.password_hash()
    if stored:
        _check_password(payload.current_password or "", stored, 403, "The current password isn't right.")
    new_hash = auth.hash_password(payload.new_password)
    with connection() as db:
        settings_store.save_password_hash(db, new_hash)
    logger.info("app password changed" if stored else "app password set")
    _set_cookie(response, new_hash)
    return _status(True, True)


@router.delete("/password")
def remove_password(payload: PasswordRemove, response: Response) -> dict[str, bool]:
    stored = settings_store.password_hash()
    if not stored:
        return _status(False, True)
    _check_password(payload.current_password, stored, 403, "The current password isn't right.")
    with connection() as db:
        settings_store.clear_password(db)
    logger.info("app password removed")
    _clear_cookie(response)
    return _status(False, True)
