"""Engine routing table: what each input extension may become (pure logic, no conversions run)."""
import pytest

import engine
import extras


@pytest.mark.parametrize("ext,must", [
    ("mp4", {"mkv", "mov", "webm", "gif", "mp3", "wav"}),
    ("mkv", {"mp4", "mov", "webm", "gif", "mp3", "wav"}),
    ("mp3", {"wav", "flac", "ogg", "m4a", "opus"}),
    ("png", {"jpg", "webp", "pdf", "gif", "ico"}),
    ("jpg", {"png", "webp", "pdf", "gif", "bmp"}),
    pytest.param("heic", {"png", "jpg", "webp", "pdf", "gif"},
                 marks=pytest.mark.skipif(not engine.HAS_HEIF, reason="pillow-heif not installed")),
    ("gif", {"mp4", "webm", "mkv", "png", "webp"}),
    ("pdf", {"png", "jpg", "txt"}),
])
def test_targets(ext, must):
    t = engine.targets_for(ext)
    assert must <= set(t)
    assert ext not in t  # never "convert to itself"
    assert len(t) == len(set(t))  # no duplicates


def test_case_and_dot_insensitive():
    assert engine.targets_for(".PNG") == engine.targets_for("png")


def test_unknown_extension_has_nothing():
    for ext in ("exe", "dll", "lnk", "zip", "", "png.exe"):
        assert engine.targets_for(ext) == []
        assert engine.actions_for(ext) == []


def test_actions():
    assert set(engine.VIDEO_ACTIONS) <= set(engine.actions_for("mp4"))
    assert "a:trim" in engine.actions_for("wav")
    assert {"a:wa", "a:discord", "a:strip", "a:size", "a:rotr"} <= set(engine.actions_for("png"))
    assert {"a:small", "a:pages", "a:strip"} <= set(engine.actions_for("pdf"))
    assert engine.actions_for("docx") == []


def test_allow_list():
    assert engine.is_allowed("png", "jpg")
    assert engine.is_allowed("mp4", "a:compress")
    assert not engine.is_allowed("png", "a:compress")
    assert not engine.is_allowed("mp3", "a:square")
    assert not engine.is_allowed("png", "exe")
    assert not engine.is_allowed("png", None)
    assert not engine.is_allowed("png", "../../x")


def test_menu_stays_under_the_windows_limit():
    assert "a:trim" not in engine.MENU_ACTIONS and "a:size" not in engine.MENU_ACTIONS
    for e in engine._BASE:
        n = len(engine.targets_for(e)) + len(set(engine.actions_for(e)) & engine.MENU_ACTIONS)
        assert n + ("a:trim" in engine.actions_for(e)) <= 16, e


def test_every_target_is_a_safe_extension():
    for e in set(engine._BASE) | set(engine.PANDOC_IN):
        for t in engine.targets_for(e):
            assert engine._EXT_RE.match(t), t


def test_output_names():
    assert engine.output_name("clip", "a:audio") == ("clip", "mp3")
    assert engine.output_name("clip", "a:trim") == ("clip (trimmed)", None)
    assert extras.output_spec("clip", "mp4", "a:wa", {}) == ("clip (WhatsApp)", "mp4")
    assert engine.output_name("photo", "jpg") == ("photo", "jpg")


def test_categories_and_labels():
    assert engine.category("png") == "image"
    assert engine.category("mp4") == "video"
    assert engine.category("a:trim") == "action"
    assert engine.label("a:wa") == "WhatsApp"
    assert engine.label("png") == "PNG"


def test_pools():
    assert engine.pool_for(r"C:\x\a.mp4", "mkv") == "media"
    assert engine.pool_for(r"C:\x\a.png", "jpg") == "light"
    assert engine.pool_for(r"C:\x\a.pdf", "png") == "light"
    assert engine.pool_for(r"C:\x\a.gif", "png") == "light"
    assert engine.pool_for(r"C:\x\a.gif", "mp4") == "media"


@pytest.mark.skipif(not engine.pandoc(), reason="pandoc not installed")
def test_pandoc_routes():
    assert "docx" in engine.targets_for("pdf")
    md = engine.targets_for("md")
    assert {"html", "docx", "epub"} <= set(md) and "md" not in md
