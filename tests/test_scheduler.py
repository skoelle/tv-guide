from datetime import datetime, timezone

from tvguide.scheduler import Scheduler, epg_due


def test_epg_due():
    now = datetime(2026, 11, 2, 11, 0, tzinfo=timezone.utc)
    assert epg_due(None, now, 60) is True
    assert epg_due("2026-11-02T11:30:00+01:00", now, 60) is False
    assert epg_due("2026-11-02T10:00:00+01:00", now, 60) is True
    assert epg_due("kaputt", now, 60) is True


def test_tick_starts_epg_chain(cfg, monkeypatch):
    from tvguide import jobs

    calls = []

    def fake_start(con, cfg, kind):
        calls.append(kind)
        return {"started": True}

    monkeypatch.setattr(jobs, "start_job", fake_start)
    scheduler = Scheduler(cfg)
    scheduler.tick(datetime(2026, 11, 7, 1, 0, tzinfo=timezone.utc))

    assert calls == ["epg_chain"]


def test_backup_due_respects_daily_time():
    from tvguide.scheduler import backup_due

    before = datetime(2026, 11, 29, 2, 29, tzinfo=timezone.utc)
    at_time = datetime(2026, 11, 29, 2, 30, tzinfo=timezone.utc)
    assert backup_due(None, before, "03:30", "Europe/Berlin") is False
    assert backup_due(None, at_time, "03:30", "Europe/Berlin") is True
    assert backup_due("2026-11-29T01:00:00+00:00", at_time, "03:30", "Europe/Berlin") is False
    assert backup_due("2026-11-28T01:00:00+00:00", at_time, "03:30", "Europe/Berlin") is True
    assert backup_due(None, before, "kaputt", "Europe/Berlin") is False


def test_tick_starts_backup(cfg, monkeypatch):
    from tvguide import jobs
    from tvguide.db import connect
    from tvguide.refresh import set_meta

    now = datetime(2026, 11, 29, 2, 30, tzinfo=timezone.utc)
    con = connect(cfg)
    set_meta(con, {"last_epg_run": now.isoformat()})
    con.close()

    calls = []

    def fake_start(con, cfg, kind):
        calls.append(kind)
        return {"started": True}

    cfg.backup_enabled = True
    monkeypatch.setattr(jobs, "start_job", fake_start)
    Scheduler(cfg).tick(now)

    assert calls == ["backup"]
