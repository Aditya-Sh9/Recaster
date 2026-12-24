"""With "move the original to the Recycle Bin" on, an original that holds more than the copy must be kept."""
import pytest

import engine


def convert_with(monkeypatch, codecs, ext_in, ext_out):
    """Run conv_media's decision with a pretend file. Returns the token it reported to."""
    monkeypatch.setattr(engine, "probe", lambda src: (10.0, codecs, 720, "matroska"))
    monkeypatch.setattr(engine, "_ffmpeg", lambda *a: None)
    monkeypatch.setattr(engine, "has_nvenc", lambda: False)
    token = engine.CancelToken()
    token.start_item()
    engine.conv_media("in." + ext_in, ext_in, ext_out, "out." + ext_out, lambda f: None, token)
    return token


@pytest.mark.parametrize("ext_out", ["mp4", "mov"])
def test_dropped_subtitles_count_as_a_loss(monkeypatch, ext_out):
    token = convert_with(monkeypatch, {"video": "h264", "audio": "aac", "subtitle": "subrip"}, "mkv", ext_out)
    assert token.lost_something()
    assert token.notes == ["Subtitles were not copied"]


def test_nothing_is_reported_when_nothing_is_lost(monkeypatch):
    plain = {"video": "h264", "audio": "aac"}
    assert not convert_with(monkeypatch, plain, "mkv", "mp4").lost_something()
    assert not convert_with(monkeypatch, {**plain, "subtitle": "mov_text"}, "mp4", "mkv").lost_something()


def test_a_loss_only_sticks_to_the_file_it_happened_to():
    token = engine.CancelToken()
    token.lose("Subtitles were not copied")
    token.start_item()
    assert not token.lost_something()
