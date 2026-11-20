import sqlite3

import pytest

from app import database, migrations, settings_store
from app.api import routes_backup
from app.services import backup
from app.services import sync as sync_service

DAY = "2026-11-01"


def save_note(client, note, day=DAY):
    response = client.put(f"/api/journal/{day}", params={"mode": "live"}, json={"mood": 4, "note": note})
    assert response.status_code == 200, response.text


def journal_note(client, day=DAY):
    return client.get(f"/api/journal/{day}", params={"mode": "live"}).json()["entry"]["note"]


def set_key(value):
    with database.connection() as db:
        settings_store.save_garmin_api_key(db, value)


def download(client, tmp_path):
    response = client.get("/api/backup")
    assert response.status_code == 200
    path = tmp_path / "download.sqlite3"
    path.write_bytes(response.content)
    return response, path


def test_backup_round_trip_strips_secrets_and_keeps_current_ones(client, tmp_path, isolated_db):
    set_key("old-garmin-key-123")
    save_note(client, "before")
    response, path = download(client, tmp_path)
    assert response.headers["content-disposition"].startswith('attachment; filename="garmin-signal-backup-')
    assert b"old-garmin-key-123" not in response.content
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM secrets").fetchone()[0] == 0
        assert db.execute("SELECT note FROM journal_entries").fetchone()[0] == "before"
    db.close()

    save_note(client, "after")
    save_note(client, "extra", day="2026-11-02")
    set_key("new-garmin-key-456")
    restored = client.post("/api/restore", content=response.content)
    assert restored.status_code == 200, restored.text
    summary = restored.json()
    assert summary["schema_version"] == migrations.LATEST_VERSION
    assert summary["restored_from_version"] == migrations.LATEST_VERSION
    assert summary["safety_copy"] and (isolated_db.parent / "backups" / summary["safety_copy"]).exists()

    assert journal_note(client) == "before"
    assert client.get("/api/journal/2026-11-02", params={"mode": "live"}).json()["entry"] is None
    assert settings_store.garmin_api_key() == "new-garmin-key-456"
    assert client.get("/api/settings").json()["live_configured"] is True
    assert not list(isolated_db.parent.glob(".restore-*"))


def test_backup_temp_file_is_removed_after_download(client, monkeypatch):
    created = []
    original = backup.create_backup
    monkeypatch.setattr(backup, "create_backup", lambda: created.append(original()) or created[-1])
    assert client.get("/api/backup").status_code == 200
    assert created and not created[0].exists()


@pytest.mark.parametrize("body", [b"hello, not a database", b"SQLite format 3\x00" + b"\x13" * 4096])
def test_restore_rejects_junk_and_corrupt_files(client, body):
    save_note(client, "keep me")
    response = client.post("/api/restore", content=body)
    assert response.status_code == 400
    assert journal_note(client) == "keep me"


def test_restore_rejects_truncated_backup(client, tmp_path):
    save_note(client, "keep me")
    response, _ = download(client, tmp_path)
    assert client.post("/api/restore", content=response.content[: len(response.content) // 2]).status_code == 400
    assert journal_note(client) == "keep me"


def test_restore_rejects_empty_body_and_foreign_database(client, tmp_path):
    assert client.post("/api/restore", content=b"").status_code == 400
    other = tmp_path / "other.sqlite3"
    with sqlite3.connect(other) as db:
        db.execute("CREATE TABLE contacts (name TEXT)")
    db.close()
    response = client.post("/api/restore", content=other.read_bytes())
    assert response.status_code == 400
    assert "not a Signal backup" in response.json()["detail"]


def test_restore_rejects_backup_from_newer_version(client, tmp_path):
    _, path = download(client, tmp_path)
    with sqlite3.connect(path) as db:
        db.execute(f"PRAGMA user_version = {migrations.LATEST_VERSION + 1}")
    db.close()
    response = client.post("/api/restore", content=path.read_bytes())
    assert response.status_code == 400
    assert "newer version of Signal" in response.json()["detail"]


def test_restore_migrates_an_older_backup(client, tmp_path):
    old = tmp_path / "v1.sqlite3"
    db = sqlite3.connect(old, isolation_level=None)
    migrations._m1_baseline(db)
    db.execute("INSERT INTO preferences(preference_key, value_json) VALUES('stride_length_cm', '77')")
    db.execute("PRAGMA user_version = 1")
    db.close()
    set_key("current-key-789")
    response = client.post("/api/restore", content=old.read_bytes())
    assert response.status_code == 200, response.text
    assert response.json()["restored_from_version"] == 1
    settings = client.get("/api/settings").json()
    assert settings["schema_version"] == migrations.LATEST_VERSION
    assert settings["stride_length_cm"] == 77
    assert settings_store.garmin_api_key() == "current-key-789"


def test_restore_is_refused_while_a_sync_runs(client, tmp_path):
    save_note(client, "before")
    response, _ = download(client, tmp_path)
    save_note(client, "after")
    assert sync_service._lock.acquire(blocking=False)
    try:
        assert client.post("/api/restore", content=response.content).status_code == 409
    finally:
        sync_service._lock.release()
    assert journal_note(client) == "after"


def test_restore_rejects_oversized_upload(client, monkeypatch, isolated_db):
    monkeypatch.setattr(routes_backup, "MAX_RESTORE_BYTES", 10)
    assert client.post("/api/restore", content=b"x" * 64).status_code == 413
    assert not list(isolated_db.parent.glob(".restore-*"))
