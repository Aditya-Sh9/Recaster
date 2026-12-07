"""IPC / command-line message validation (app.valid_msg): strict schema + engine allow-list."""
import pytest

from app import valid_msg


@pytest.fixture
def png(tmp_path):
    f = tmp_path / "pic.png"
    f.write_bytes(b"x")
    return str(f)


@pytest.fixture
def mp4(tmp_path):
    f = tmp_path / "clip.mp4"
    f.write_bytes(b"x")
    return str(f)


def test_simple_commands():
    assert valid_msg({"cmd": "ping"}) == {"cmd": "ping"}
    assert valid_msg({"cmd": "welcome"}) == {"cmd": "welcome"}
    assert valid_msg({"cmd": "quit"}) == {"cmd": "quit"}
    assert valid_msg({"cmd": "quit", "path": "x"}) is None
    assert valid_msg({"cmd": "ping", "x": 1}) is None


def test_convert_ok(png):
    assert valid_msg({"cmd": "convert", "path": png, "target": "jpg"}) == {"cmd": "convert", "path": png,
                                                                         "target": "jpg"}


def test_trim(mp4, png):
    assert valid_msg({"cmd": "trim", "path": mp4}) == {"cmd": "trim", "path": mp4}
    assert valid_msg({"cmd": "trim", "path": png}) is None  # images can't be trimmed


@pytest.mark.parametrize("bad", [
    None, [], "convert", {}, {"cmd": 1}, {"cmd": "shell", "path": "x"},
    {"cmd": "convert", "path": "C:\\nope\\missing.png", "target": "jpg"},
    {"cmd": "convert", "path": "\\\\srv\\share\\a.png", "target": "jpg"},
])
def test_rejects(bad):
    assert valid_msg(bad) is None


def test_rejects_bad_targets_and_extra_keys(png, mp4):
    assert valid_msg({"cmd": "convert", "path": png, "target": "exe"}) is None
    assert valid_msg({"cmd": "convert", "path": png, "target": 5}) is None
    assert valid_msg({"cmd": "convert", "path": png, "target": "jpg", "extra": 1}) is None
    assert valid_msg({"cmd": "convert", "path": mp4, "target": "a:trim"}) is None  # trim needs the panel
    assert valid_msg({"cmd": "convert", "path": png}) is None
