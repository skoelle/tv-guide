"""Web-Tests brauchen fastapi und httpx (nach ./setup.sh vorhanden)."""
import re

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from tvguide.db import connect  # noqa: E402
from tvguide.matching import run_match  # noqa: E402
from tvguide.web.app import create_app  # noqa: E402

_URL_RE = re.compile(r'\b(?:href|src|action|formaction|hx-(?:get|post|put|delete|patch))="([^"]*)"')


def _relative_urls(html: str) -> list[str]:
    return [u for u in _URL_RE.findall(html)
            if u and not u.startswith(("/", "http://", "https://", "#", "?"))]


@pytest.fixture
def client(cfg):
    connect(cfg).close()
    return TestClient(create_app(cfg))


def test_healthz(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["ok"] is True


def test_index(client):
    r = client.get("/")
    assert r.status_code == 200 and "Jetzt" in r.text


def test_status_page(client):
    r = client.get("/status")
    assert r.status_code == 200
    assert "Sendungen" in r.text
    assert "Backup jetzt erstellen" in r.text


def test_api_status(client):
    r = client.get("/api/status")
    data = r.json()
    assert data["epg"]["events"] == 3
    assert data["imdb"]["titles"] == 1


def test_urls_sind_root_absolut(client):
    for path in ("/", "/browse", "/review", "/searches", "/status"):
        html = client.get(path).text
        assert _relative_urls(html) == [], path


def test_index_zeigt_jetzt(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Läuft gerade" in r.text
    assert "Heute Abend" in r.text


def test_browse_seite(client):
    r = client.get("/browse")
    assert r.status_code == 200
    assert "Stöbern" in r.text


def test_browse_upcoming_filter(client):
    r = client.get("/browse?upcoming=1&at=1793538000")
    assert r.status_code == 200
    assert "nur zukünftige" in r.text
    assert "upcoming=1" in r.text


def test_api_browse_leer(client):
    r = client.get("/api/browse")
    assert r.status_code == 200
    assert r.json()["total"] == 0


def test_api_now(client):
    r = client.get("/api/now")
    assert r.status_code == 200
    assert r.json()["running"] == []


def test_work_unbekannt_ist_404(client):
    assert client.get("/work/tt0000000").status_code == 404


def test_person_page_zeigt_sendungen(cfg):
    con = connect(cfg)
    run_match(con, cfg)
    con.execute("UPDATE show_match SET tconst='tt0086659', status='auto'")
    con.commit()
    con.close()
    client = TestClient(create_app(cfg))
    html = client.get("/person/nm2?at=1793538000").text
    assert "Jane Smith" in html
    assert "Sendung 0" in html
    assert "Kommende Sendungen" in html
    assert 'href="https://www.imdb.com/name/nm2/"' in html
    assert _relative_urls(html) == []
    past = client.get("/person/nm2?at=1793600000").text
    assert "Vergangene Sendungen anzeigen" in past
    assert client.get("/person/nm999").status_code == 404
    assert client.get("/person/ungueltig").status_code == 404


def test_status_zeigt_sync_buttons(client):
    r = client.get("/status")
    assert "EPG jetzt importieren" in r.text
    assert "IMDb jetzt neu bauen" in r.text
    assert 'hx-post="/api/jobs/epg"' in r.text
    assert 'hx-post="/api/jobs/imdb"' in r.text


def test_jobs_api_und_partial(client):
    assert client.get("/api/jobs").json()["running"] is False
    assert client.get("/partials/jobs").status_code == 200


def test_status_zeigt_letzten_import_mit_aenderungen(client):
    assert "Letzter Import mit Änderungen" in client.get("/status").text


def test_job_detail_zeigt_log(client, cfg, tmp_path):
    log = tmp_path / "job.log"
    log.write_text("hallo log", encoding="utf-8")
    con = connect(cfg)
    cur = con.execute(
        "INSERT INTO jobs (kind, status, started_at, finished_at, message, log_path)"
        " VALUES ('epg','ok','x','y','fertig',?)", (str(log),))
    con.commit()
    job_id = cur.lastrowid
    con.close()

    r = client.get(f"/partials/jobs/{job_id}")
    assert r.status_code == 200
    assert "hallo log" in r.text
    assert client.get(f"/api/jobs/{job_id}/log").text == "hallo log"
    assert client.get("/partials/jobs/9999").status_code == 404
    assert "hallo log" not in client.get("/status").text


def test_laufender_job_zeigt_log_oben(client, cfg, tmp_path):
    log = tmp_path / "job.log"
    log.write_text("live log", encoding="utf-8")
    con = connect(cfg)
    con.execute(
        "INSERT INTO jobs (kind, status, started_at, log_path)"
        " VALUES ('epg','running','x',?)", (str(log),))
    con.commit()
    con.close()

    r = client.get("/status")
    assert "Läuft:" in r.text
    assert "live log" in r.text


def test_job_api_startet(client, cfg, monkeypatch):
    from tvguide import jobs

    def fake_run(cfg, kind, log):
        log("stub")
        return "ok"

    monkeypatch.setattr(jobs, "run_kind", fake_run)
    r = client.post("/api/jobs/epg")
    assert r.status_code == 202
    assert r.json()["started"] is True
    con = connect(cfg)
    row = con.execute("SELECT kind, status FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
    con.close()
    assert tuple(row) == ("epg", "running") or tuple(row) == ("epg", "ok")


def test_job_api_busy(client, cfg):
    con = connect(cfg)
    con.execute("INSERT INTO jobs (kind, status, started_at) VALUES ('epg','running','x')")
    con.commit()
    con.close()
    assert client.post("/api/jobs/imdb").status_code == 409


def test_job_api_lehnt_unbekannt_ab(client):
    assert client.post("/api/jobs/nope").status_code == 404
    assert client.post("/jobs/epg").status_code in (404, 405)


def test_poster_route(client, cfg):
    cfg.posters_dir.mkdir(parents=True, exist_ok=True)
    (cfg.posters_dir / "tt0086659.jpg").write_bytes(b"image-bytes")
    con = connect(cfg)
    con.execute(
        "INSERT INTO posters (tconst, tmdb_id, media_type, poster_path, image_file, status, fetched_at) "
        "VALUES ('tt0086659', 821, 'tv', '/x.jpg', 'tt0086659.jpg', 'ok', '2026-11-06T00:00:00Z')")
    con.commit()
    con.close()
    r = client.get("/poster/tt0086659")
    assert r.status_code == 200
    assert r.content == b"image-bytes"
    assert r.headers["content-type"] == "image/jpeg"
    assert client.get("/poster/nope").status_code == 404


def test_status_zeigt_support_api_und_matching_button(client):
    html = client.get("/status").text
    assert "Support-API" in html
    assert "Matching neu berechnen" in html
    assert "IMDb/TMDb" in html
    assert "TMDB-Poster" in html
    assert 'hx-post="/api/jobs/match"' in html


def test_job_api_match_startet(client, cfg, monkeypatch):
    from tvguide import jobs

    def fake_run(cfg, kind, log):
        log("stub")
        return "ok"

    monkeypatch.setattr(jobs, "run_kind", fake_run)
    r = client.post("/api/jobs/match")
    assert r.status_code == 202
    assert r.json()["started"] is True


def test_status_zeigt_letzte_zuordnung(cfg):
    con = connect(cfg)
    run_match(con, cfg)
    con.close()
    html = TestClient(create_app(cfg)).get("/status").text
    assert "zuletzt" in html
