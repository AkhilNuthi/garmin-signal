"""Zero-config ML worker: a generated token shared through a file."""
import os
import stat

import pytest

from app import database, settings_store


@pytest.fixture(autouse=True)
def no_env_token(monkeypatch):
    monkeypatch.delenv("ML_INGEST_TOKEN", raising=False)


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_token_is_generated_once_and_persisted():
    first = settings_store.ml_ingest_token()
    assert len(first) >= 40
    assert settings_store.ml_ingest_token() == first
    with database.connection() as db:
        assert db.execute("SELECT value FROM secrets WHERE secret_key='ml_ingest_token'").fetchone()[0] == first


def test_env_token_wins(monkeypatch):
    settings_store.ml_ingest_token()
    monkeypatch.setenv("ML_INGEST_TOKEN", " from-env ")
    assert settings_store.ml_ingest_token() == "from-env"


def test_startup_writes_the_token_file_next_to_the_database(client, isolated_db):
    path = isolated_db.parent / "ml_ingest_token"
    assert path.read_text(encoding="utf-8").strip() == settings_store.ml_ingest_token()
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o640


def test_token_file_holds_the_env_token_when_set(monkeypatch, isolated_db):
    monkeypatch.setenv("ML_INGEST_TOKEN", "from-env")
    assert settings_store.write_ml_token_file().read_text(encoding="utf-8").strip() == "from-env"

