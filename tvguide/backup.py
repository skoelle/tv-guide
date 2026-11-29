"""Taegliches Backup der drei SQLite-Datenbanken.

Die Sicherung erfolgt per SQLite-Backup-API (WAL-sicher) in ein
Datumsverzeichnis unter `[backup].dir`. Alte Staende werden nach
`[backup].keep_days` entfernt.
"""
from __future__ import annotations

import os
import re
import shutil
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import Config

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _size_text(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}".replace(".", ",")
        value /= 1024
    return f"{size} B"


def _remove_sidecars(path: Path) -> None:
    for suffix in ("-wal", "-shm"):
        try:
            Path(f"{path}{suffix}").unlink()
        except FileNotFoundError:
            pass


def _remove(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass
    _remove_sidecars(path)


def _open_source(path: Path, log) -> sqlite3.Connection:
    try:
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return con
    except sqlite3.Error as exc:
        try:
            con.close()
        except (NameError, sqlite3.Error):
            pass
        log(f"  {path.name}: readonly open failed ({exc}); using read-write connection")
        return sqlite3.connect(str(path), timeout=10)


def _check(path: Path) -> None:
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        con.execute("SELECT count(*) FROM sqlite_master").fetchone()
    finally:
        con.close()


def _backup_db(src: Path, dst: Path, log) -> int:
    if not src.exists():
        raise FileNotFoundError(f"Datenbank fehlt: {src}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    _remove(tmp)
    src_con = _open_source(src, log)
    try:
        dst_con = sqlite3.connect(str(tmp))
        try:
            src_con.backup(dst_con)
            dst_con.commit()
        finally:
            dst_con.close()
        _check(tmp)
    except Exception:
        _remove(tmp)
        raise
    finally:
        src_con.close()
    _remove_sidecars(dst)
    os.replace(tmp, dst)
    _remove(tmp)
    size = dst.stat().st_size
    log(f"  {src.name} -> {dst} ({_size_text(size)})")
    return size


def _prune(target: Path, keep_days: int, today: date, log) -> int:
    if not target.exists():
        return 0
    cutoff = today - timedelta(days=max(1, keep_days) - 1)
    removed = 0
    for child in sorted(target.iterdir()):
        if not child.is_dir() or not _DATE_RE.match(child.name):
            continue
        try:
            day = datetime.strptime(child.name, "%Y-%m-%d").date()
        except ValueError:
            continue
        if day < cutoff:
            shutil.rmtree(child)
            removed += 1
            log(f"  entfernt: {child}")
    return removed


def _local_now(cfg: Config, now: datetime | None) -> datetime:
    tz = ZoneInfo(cfg.timezone)
    if now is None:
        return datetime.now(tz)
    if now.tzinfo is None:
        return now.replace(tzinfo=tz)
    return now.astimezone(tz)


def run_backup_job(cfg: Config, log=print, dest: str | Path | None = None,
                   now: datetime | None = None) -> str:
    """Sichert epg.db, imdb.db und app.db und entfernt alte Datumsverzeichnisse."""
    target = Path(dest) if dest is not None else cfg.backup_path
    local_now = _local_now(cfg, now)
    day_dir = target / local_now.strftime("%Y-%m-%d")
    log(f"Backup nach {day_dir}")

    sources = (("epg", cfg.epg_db), ("imdb", cfg.imdb_db), ("app", cfg.app_db))
    total = 0
    for name, src in sources:
        total += _backup_db(src, day_dir / f"{name}.db", log)

    removed = _prune(target, cfg.backup_keep_days, local_now.date(), log)
    message = f"backup: {len(sources)} DBs, {_size_text(total)} -> {day_dir}"
    if removed:
        message += f", {removed} alte Staende entfernt"
    log(message)
    return message
