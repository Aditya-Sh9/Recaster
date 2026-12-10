"""Share presets, edits, size targets and inspect. Real conversions on small files generated in a temp folder."""
import os
import subprocess

import pytest

import engine
import extras
import prefs
import ui

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

HAS_FFMPEG = bool(engine.find_exe("ffmpeg") and engine.find_exe("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")


def size(p):
    return os.path.getsize(p)


# ---------------- parsers ----------------
@pytest.mark.parametrize("text,n", [("200 KB", 200_000), ("200kb", 200_000), ("1.5 MB", 1_500_000),
                                    ("2", 2_000_000), ("1,5m", 1_500_000), ("1 GB", 1_000_000_000)])
def test_parse_size(text, n):
    assert extras.parse_size(text) == n


@pytest.mark.parametrize("bad", ["", "abc", "-5 MB", "1 KB", "9999 GB", "5 TB"])
def test_parse_size_rejects(bad):
    with pytest.raises(engine.BadInput):
        extras.parse_size(bad)


def test_parse_pages():
    assert extras.parse_pages("1-3, 5") == [0, 1, 2, 4]
    assert extras.parse_pages("3,1,3") == [2, 0]
    for bad in ("", "0", "3-1", "a", "1;2"):
        with pytest.raises(engine.BadInput):
            extras.parse_pages(bad)
    with pytest.raises(engine.BadInput):
        extras.parse_pages("4", count=3)


# ---------------- tabs ----------------
def test_tabs_are_short_and_start_with_most_used():
    for ext in ("png", "jpg", "mp4", "mp3", "pdf"):
        t, a = engine.targets_for(ext), engine.actions_for(ext)
        tabs = ui.build_tabs(t, a, extras.top_defaults(ext, t)[:4])
        assert next(iter(tabs)) == "top" and list(tabs)[-1] == "info"
        for name in ("top", "share", "edit"):
            assert len(tabs.get(name, [])) <= 6, (ext, name)


def test_every_button_is_an_allowed_action():
    for ext in ("png", "mp4", "mp3", "pdf"):
        t, a = engine.targets_for(ext), engine.actions_for(ext)
        for items in ui.build_tabs(t, a, []).values():
            for tid, _ in items:
                assert tid.startswith("menu:") or engine.is_allowed(ext, tid), (ext, tid)


def test_most_used_follows_history(tmp_path, monkeypatch):
    monkeypatch.setattr(prefs, "PREFS", str(tmp_path / "p.json"))
    monkeypatch.setattr(prefs, "SETTINGS", str(tmp_path / "s.json"))
    p = prefs.Prefs()
    avail = engine.targets_for("png") + engine.actions_for("png")
    defaults = extras.top_defaults("png", engine.targets_for("png"))
    first = p.top("png", avail, defaults)
    assert len(first) == 4 == len(set(first)) and first[0] == "a:wa"
    p.record(["png"], "a:strip")
    p.record(["png"], "a:strip")
    p.record(["png"], "ico")
    assert p.top("png", avail, defaults)[:2] == ["a:strip", "ico"]


# ---------------- images ----------------
@pytest.fixture
def photo(tmp_path):
    """A noisy 2400x1600 JPEG (hard to compress) carrying a camera name and a GPS block."""
    im = Image.effect_noise((2400, 1600), 60).convert("RGB")
    ex = Image.Exif()
    ex[272] = "TestCam"
    ex.get_ifd(0x8825)[1] = "N"
    p = tmp_path / "photo.jpg"
    im.save(p, quality=95, exif=ex)
    return str(p)


@pytest.mark.parametrize("target,limit,long_side", [
    ("a:wa", 5_000_000, 1600), ("a:discord", 19_000_000, 4096), ("a:twitter", 5_000_000, 1600),
    ("a:email", 1_000_000, 1600),
])
def test_image_share(photo, target, limit, long_side):
    out = engine.convert(photo, target)[0]
    assert size(out) <= limit
    with Image.open(out) as im:
        assert max(im.size) <= long_side and not im.getexif().get(272)


def test_square_and_web(photo):
    with Image.open(engine.convert(photo, "a:square")[0]) as im:
        assert im.size == (1080, 1080)
    out = engine.convert(photo, "a:web")[0]
    assert out.endswith(".webp") and size(out) < size(photo)


@pytest.mark.parametrize("n", [100_000, 200_000, 1_000_000])
def test_image_under_a_size(photo, n):
    out = engine.convert(photo, "a:size", opts={"bytes": n})[0]
    assert size(out) <= n


def test_size_needs_a_number(photo):
    with pytest.raises(engine.BadInput):
        engine.convert(photo, "a:size")


def test_strip_removes_camera_and_location(photo):
    out = engine.convert(photo, "a:strip")[0]
    with Image.open(out) as im:
        ex = im.getexif()
        assert not ex.get(272) and not ex.get_ifd(0x8825)
        assert im.size == (2400, 1600)


def test_strip_jpeg_is_lossless_and_drops_trailing_data(photo, tmp_path):
    with open(photo, "ab") as f:
        f.write(b"APPENDED-VIDEO-WITH-LOCATION")
    out = engine.convert(photo, "a:strip")[0]
    with Image.open(photo) as a, Image.open(out) as b:
        assert a.tobytes() == b.tobytes()          # not one pixel changed
    data = open(out, "rb").read()
    assert size(out) < size(photo) and b"APPENDED" not in data and b"TestCam" not in data


def test_strip_jpeg_progressive(tmp_path):
    p = tmp_path / "prog.jpg"
    Image.effect_noise((600, 400), 50).convert("RGB").save(p, progressive=True, comment=b"secret note")
    out = engine.convert(str(p), "a:strip")[0]
    with Image.open(p) as a, Image.open(out) as b:
        assert a.tobytes() == b.tobytes()
    assert b"secret note" not in open(out, "rb").read()


def test_sideways_photo_is_turned_upright(tmp_path):
    p = tmp_path / "side.jpg"
    ex = Image.Exif()
    ex[274] = 6
    Image.new("RGB", (60, 40), "red").save(p, exif=ex)
    with Image.open(engine.convert(str(p), "a:strip")[0]) as im:
        assert im.size == (40, 60) and not im.getexif().get(274)


def test_rotate_and_resize(photo):
    with Image.open(engine.convert(photo, "a:rotr")[0]) as im:
        assert im.size == (1600, 2400)
    with Image.open(engine.convert(photo, "a:r50")[0]) as im:
        assert im.size == (1200, 800)


def test_transparent_png_stays_transparent_when_rotated(tmp_path):
    p = tmp_path / "logo.png"
    Image.new("RGBA", (40, 20), (0, 0, 0, 0)).save(p)
    with Image.open(engine.convert(str(p), "a:rotl")[0]) as im:
        assert im.mode == "RGBA" and im.size == (20, 40) and im.getpixel((0, 0))[3] == 0


def test_original_is_never_touched(photo):
    before = extras.sha256(photo)
    for t in ("a:strip", "a:rotr", "a:wa"):
        engine.convert(photo, t)
    assert extras.sha256(photo) == before


def test_inspect_photo(photo):
    rows = dict(extras.inspect(photo))
    assert rows["Dimensions"] == "2400 × 1600"
    assert rows["Camera"] == "TestCam" and rows["Location"] == "Saved in this photo"


# ---------------- pdf ----------------
@pytest.fixture
def pdf(tmp_path):
    """Six pages, each one big picture (like a scan)."""
    pages = [Image.effect_noise((1700, 2200), 25).convert("RGB") for _ in range(6)]
    p = tmp_path / "scan.pdf"
    pages[0].save(p, save_all=True, append_images=pages[1:], resolution=200, quality=95, author="Someone")
    return str(p)


def page_count(path):
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(path)
    try:
        return len(d)
    finally:
        d.close()


def test_pdf_compress(pdf):
    out = engine.convert(pdf, "a:small")[0]
    assert size(out) < size(pdf) * 0.8 and page_count(out) == 6


def test_pdf_under_a_size(pdf):
    out = engine.convert(pdf, "a:size", opts={"bytes": 600_000})[0]
    assert size(out) <= 600_000 and page_count(out) == 6


def test_pdf_pages_and_split(pdf):
    out = engine.convert(pdf, "a:pages", opts={"pages": "2-3, 6"})[0]
    assert page_count(out) == 3
    made = engine.convert(pdf, "a:split")
    assert os.path.isdir(made[0]) and len(os.listdir(made[0])) == 6


def test_pdf_pages_out_of_range_leaves_nothing_behind(pdf):
    before = set(os.listdir(os.path.dirname(pdf)))
    with pytest.raises(engine.BadInput):
        engine.convert(pdf, "a:pages", opts={"pages": "9"})
    assert set(os.listdir(os.path.dirname(pdf))) == before


def test_pdf_rotate_and_strip(pdf):
    import pypdfium2 as pdfium
    d = pdfium.PdfDocument(engine.convert(pdf, "a:rotr")[0])
    assert d[0].get_rotation() == 90
    d.close()
    d = pdfium.PdfDocument(engine.convert(pdf, "a:strip")[0])
    assert not d.get_metadata_value("Author")
    d.close()


def test_pdf_inspect(pdf):
    assert dict(extras.inspect(pdf))["Pages"] == "6"


# ---------------- video / audio ----------------
def ffmpeg(*args):
    subprocess.run([engine.find_exe("ffmpeg"), "-v", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    """6 s of 720p test pattern with a tone and a location tag, about 3-6 MB."""
    p = tmp_path_factory.mktemp("v") / "clip.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=6", "-f", "lavfi", "-i", "sine=d=6",
           "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "5M", "-c:a", "aac", "-shortest",
           "-metadata", "location=+12.3456+065.4321/", str(p))
    return str(p)


@needs_ffmpeg
@pytest.mark.parametrize("target", ["a:wa", "a:discord", "a:email", "a:twitter"])
def test_video_share(clip, target):
    out = engine.convert(clip, target)[0]
    assert size(out) < 19_000_000 and engine.probe(out)[1]["video"] == "h264"


@needs_ffmpeg
def test_video_under_a_size(clip):
    out = engine.convert(clip, "a:size", opts={"bytes": 1_000_000})[0]
    assert size(out) <= 1_000_000


@needs_ffmpeg
def test_video_rotate_and_strip(clip):
    assert engine.probe(engine.convert(clip, "a:rotr")[0])[2] == 1280
    out = engine.convert(clip, "a:strip")[0]
    tags = subprocess.run([engine.find_exe("ffprobe"), "-v", "error", "-show_entries", "format_tags", out],
                          capture_output=True, text=True).stdout
    assert "location" not in tags


@needs_ffmpeg
def test_audio_share_and_size(tmp_path):
    p = tmp_path / "tone.wav"
    ffmpeg("-f", "lavfi", "-i", "sine=d=20", str(p))
    out = engine.convert(str(p), "a:size", opts={"bytes": 200_000})[0]
    assert out.endswith(".m4a") and size(out) <= 200_000
    assert size(engine.convert(str(p), "a:discord")[0]) < 19_000_000
