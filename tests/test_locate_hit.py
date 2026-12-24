"""Which file is under the pointer. Picking the wrong one converts the wrong file."""
import pytest

from locate import Locator

# Three icons in a row; "tall" has a two-line name. Rects are (left, top, right, bottom).
ICONS = [("a.png", (0, 0, 100, 80)), ("tall name.png", (120, 0, 220, 120)), ("c.png", (240, 0, 340, 80))]


def hit(x, y, items=ICONS):
    found = Locator._cell_hit(items, x, y)
    return found[0] if found else None


@pytest.mark.parametrize("x,y,expected", [
    (50, 40, "a.png"),            # middle of an icon
    (50, 110, "a.png"),           # below a short label, still inside the row's cell
    (170, 110, "tall name.png"),
    (105, 40, "a.png"),           # in the gap, nearer the left icon
    (115, 40, "tall name.png"),   # in the gap, nearer the right icon
])
def test_pointer_picks_the_nearest_icon_in_the_row(x, y, expected):
    assert hit(x, y) == expected


def test_tightly_packed_icons_split_the_gap_down_the_middle():
    packed = [("left.png", (0, 0, 100, 80)), ("right.png", (104, 0, 204, 80))]
    assert hit(101, 40, packed) == "left.png"
    assert hit(103, 40, packed) == "right.png"


@pytest.mark.parametrize("x,y", [(50, 129), (400, 40), (-9, 40), (50, -9)])
def test_empty_space_picks_nothing(x, y):
    assert hit(x, y) is None


def test_empty_folder():
    assert hit(10, 10, []) is None


def test_details_view_rows_do_not_bleed_into_each_other():
    rows = [(f"{i}.txt", (0, i * 20, 600, i * 20 + 20)) for i in range(5)]
    for i in range(5):
        assert hit(300, i * 20 + 10, rows) == f"{i}.txt"


@pytest.fixture
def folder(tmp_path):
    for n in ("report.docx", "report.pdf", "photo.png"):
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "photo").mkdir()
    return str(tmp_path)


def test_full_name_is_exact(folder):
    assert Locator._match(folder, "report.pdf", hidden=False).endswith("report.pdf")


def test_hidden_extensions_match_a_unique_stem(folder):
    assert Locator._match(folder, "photo", hidden=True).endswith("photo.png")


def test_hidden_extensions_never_guess_between_two_files(folder):
    assert Locator._match(folder, "report", hidden=True) is None


def test_missing_file_or_folder(folder):
    assert Locator._match(folder, "nope.png", hidden=False) is None
    assert Locator._match(folder + r"\gone", "a.png", hidden=False) is None
