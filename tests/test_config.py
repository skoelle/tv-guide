from pathlib import Path

from tvguide.config import load_config


def test_defaults_without_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("TVGUIDE_CONFIG", raising=False)
    cfg = load_config()
    assert cfg.source is None
    assert cfg.port == 8085
    assert cfg.epg_db == (tmp_path / "data" / "epg.db").resolve()
    assert cfg.imdb_raw_dir == (tmp_path / "imdb_raw").resolve()
    assert cfg.backup_enabled is False


def test_relative_paths_follow_config_file(tmp_path):
    sub = tmp_path / "proj"
    sub.mkdir()
    f = sub / "config.toml"
    f.write_text('''
[paths]
epg_db = "daten/epg.db"
app_db = "/tmp/abs/app.db"
[server]
port = 9090
[matching]
auto_threshold = 1.2
[channel_groups]
retro = ["TELE 5", "ONE"]
''')
    cfg = load_config(f)
    assert cfg.epg_db == (sub / "daten" / "epg.db").resolve()
    assert cfg.app_db == Path("/tmp/abs/app.db")
    assert cfg.port == 9090
    assert cfg.auto_threshold == 1.2
    assert cfg.channel_groups == {"retro": ["TELE 5", "ONE"]}


def test_imdb_raw_dir_override(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('[imdb]\nraw_dir = "raw-data"\n')
    assert load_config(f).imdb_raw_dir == (tmp_path / "raw-data").resolve()

    f.write_text('[imdb]\nraw_dir = "/mnt/imdb_raw"\n')
    assert load_config(f).imdb_raw_dir == Path("/mnt/imdb_raw")


def test_missing_explicit_file(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "gibt-es-nicht.toml")


def test_tvheadend_options(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('''
[epg]
url = "http://tvh:9981/xmltv/channels"
user = "epg-user"

[tvheadend]
url = "http://tvh:9981/api/"
user = "dvr-user"
dvr_config = "Mein Profil"
''')
    cfg = load_config(f)
    assert cfg.tvh_url == "http://tvh:9981/api"
    assert cfg.tvh_user == "dvr-user"
    assert cfg.tvh_dvr_config == "Mein Profil"


def test_poster_paths_and_defaults(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('''
[posters]
language = "en-US"
image_size = "w185"
cache_dir = "bilder"
refresh_days = 90
''')
    cfg = load_config(f)
    assert cfg.poster_language == "en-US"
    assert cfg.poster_image_size == "w185"
    assert cfg.poster_cache_dir == (tmp_path / "bilder").resolve()
    assert cfg.posters_dir == cfg.poster_cache_dir
    assert cfg.poster_refresh_days == 90


def test_backup_options(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('''
[backup]
enabled = true
dir = "sicherungen"
keep_days = 5
time = "02:15"
''')
    cfg = load_config(f)
    assert cfg.backup_enabled is True
    assert cfg.backup_path == (tmp_path / "sicherungen").resolve()
    assert cfg.backup_keep_days == 5
    assert cfg.backup_time == "02:15"


def test_backup_section_enables_by_default(tmp_path):
    f = tmp_path / "config.toml"
    f.write_text('[backup]\ndir = "sicherungen"\n')
    assert load_config(f).backup_enabled is True
