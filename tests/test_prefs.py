"""Smart chip ordering and the bounded/sanitised settings + counts files."""
import json

import pytest

import prefs


@pytest.fixture
def P(tmp_path, monkeypatch):
    monkeypatch.setattr(prefs, "PREFS", str(tmp_path / "prefs.json"))
    monkeypatch.setattr(prefs, "SETTINGS", str(tmp_path / "settings.json"))
    return tmp_path


def test_order_default_and_counts(P):
    p = prefs.Prefs()
    t = ["jpg", "webp", "pdf", "gif", "ico"]
    assert p.order("png", t) == t
    p.record(["png"], "gif")
    p.record(["png"], "gif")
    p.record(["PNG"], "pdf")
    assert p.order("png", t) == ["gif", "pdf", "jpg", "webp", "ico"]
    assert prefs.Prefs().order("png", t)[0] == "gif"  # persisted


def test_record_ignores_disallowed(P):
    p = prefs.Prefs()
    p.record(["png"], "exe")
    p.record(["zzz"], "png")
    assert p.counts == {}


def test_load_sanitises(P):
    (P / "prefs.json").write_text(json.dumps({"counts": {"png": {"jpg": 3, "evil": 9, "gif": -1},
                                                         "x" * 20: {"a": 1}, "mp4": "bad"}}))
    (P / "settings.json").write_text(json.dumps({"compress_crf": 99, "video_workers": 0, "notify": "loud",
                                                 "hover_enabled": "yes", "unknown": 1}))
    p = prefs.Prefs()
    assert p.counts == {"png": {"jpg": 3}}
    assert p.get("compress_crf") == 35 and p.get("video_workers") == 1
    assert p.get("notify") == "smart" and p.get("hover_enabled") is True
    assert "unknown" not in p.settings


def test_corrupt_files_fall_back(P):
    (P / "prefs.json").write_text("{not json")
    (P / "settings.json").write_text("[]")
    p = prefs.Prefs()
    assert p.counts == {} and p.settings == prefs.DEFAULTS


def test_settings_text_covers_every_setting():
    import ui
    assert set(ui.SETTINGS_TEXT) == set(prefs.DEFAULTS)
