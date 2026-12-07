"""Source validation and collision-free output naming."""
import os

import pytest

import engine


def test_accepts_regular_file(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    assert engine.validate_source(str(f)) == os.path.normpath(str(f))


@pytest.mark.parametrize("bad", ["", "a.png", r"\\server\share\a.png", "//server/share/a.png", "C:a.png",
                                 "C:\\x\x00.png", 123, None])
def test_rejects_bad_paths(bad):
    with pytest.raises(engine.BadInput):
        engine.validate_source(bad)


def test_rejects_ads_dir_and_missing(tmp_path):
    f = tmp_path / "a.png"
    f.write_bytes(b"x")
    for bad in (str(f) + ":stream", str(tmp_path), str(tmp_path / "missing.png")):
        with pytest.raises(engine.BadInput):
            engine.validate_source(bad)


def test_reserve_output_never_overwrites(tmp_path):
    created = []
    (tmp_path / "a.jpg").write_bytes(b"keep")
    p1 = engine.reserve_output(str(tmp_path), "a", "jpg", created)
    p2 = engine.reserve_output(str(tmp_path), "a", "jpg", created)
    assert os.path.basename(p1) == "a (1).jpg" and os.path.basename(p2) == "a (2).jpg"
    assert (tmp_path / "a.jpg").read_bytes() == b"keep"
    assert created == [p1, p2]


@pytest.mark.parametrize("ext", ["", "exe.", "j/g", "toolong", "..", "PNG"])
def test_reserve_output_rejects_bad_ext(tmp_path, ext):
    with pytest.raises(engine.BadInput):
        engine.reserve_output(str(tmp_path), "a", ext, [])


def test_reserve_output_stays_in_folder(tmp_path):
    with pytest.raises(engine.BadInput):
        engine.reserve_output(str(tmp_path), "..\\escape", "png", [])
