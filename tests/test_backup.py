import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from tvguide.backup import run_backup_job
from tvguide.db import connect


NOW = datetime(2026, 11, 29, 2, 30, tzinfo=timezone.utc)


def _backup_dir(cfg) -> Path:
    return cfg.backup_path


def test_backup_creates_all_databases(cfg):
    con = connect(cfg)
    con.execute("INSERT INTO app_meta (key, value) VALUES ('probe', 'ja')")
    con.commit()
    con.close()

    message = run_backup_job(cfg, log=lambda line="": None, now=NOW)

    day = _backup_dir(cfg) / "2026-11-29"
    assert (day / "epg.db").is_file()
    assert (day / "imdb.db").is_file()
    assert (day / "app.db").is_file()
    assert "3 DBs" in message

    backup = sqlite3.connect(day / "app.db")
    try:
        assert backup.execute("SELECT value FROM app_meta WHERE key='probe'").fetchone()[0] == "ja"
    finally:
        backup.close()


def test_backup_reads_committed_wal_data(cfg):
    con = connect(cfg)
    con.execute("INSERT INTO app_meta (key, value) VALUES ('wal', 'sichtbar')")
    con.commit()

    run_backup_job(cfg, log=lambda line="": None, now=NOW)
    con.close()

    backup = sqlite3.connect(_backup_dir(cfg) / "2026-11-29" / "app.db")
    try:
        assert backup.execute("SELECT value FROM app_meta WHERE key='wal'").fetchone()[0] == "sichtbar"
    finally:
        backup.close()


def test_retention_keeps_requested_days(cfg):
    connect(cfg).close()
    cfg.backup_keep_days = 3
    target = _backup_dir(cfg)
    for day in ("2026-11-25", "2026-11-26", "2026-11-27", "2026-11-28"):
        (target / day).mkdir(parents=True)
        (target / day / "old.db").write_bytes(b"x")
    foreign = target / "app_20260101_000000.db"
    foreign.write_bytes(b"keep")

    run_backup_job(cfg, log=lambda line="": None, now=NOW)

    assert not (target / "2026-11-25").exists()
    assert not (target / "2026-11-26").exists()
    assert (target / "2026-11-27").is_dir()
    assert (target / "2026-11-28").is_dir()
    assert (target / "2026-11-29").is_dir()
    assert foreign.is_file()


def test_missing_database_raises(cfg):
    cfg.epg_db.unlink()
    with pytest.raises(FileNotFoundError):
        run_backup_job(cfg, log=lambda line="": None, now=NOW)
