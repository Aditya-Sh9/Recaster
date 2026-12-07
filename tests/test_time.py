"""Trim time parsing/formatting and range validation."""
import pytest

import engine


@pytest.mark.parametrize("text,sec", [("90", 90), ("90.5", 90.5), ("1:30", 90), ("01:02:03.25", 3723.25),
                                      (" 0:05 ", 5), ("0", 0), ("59:59", 3599)])
def test_parse_ok(text, sec):
    assert engine.parse_time(text) == pytest.approx(sec)


@pytest.mark.parametrize("text", ["", "abc", "1:60", "1:2:3:4", "-5", "1e3", "1:30:", "1,5", "1:75:00", None])
def test_parse_bad(text):
    with pytest.raises(engine.BadInput):
        engine.parse_time(text)


def test_fmt():
    assert engine.fmt_time(65.5) == "1:05.50"
    assert engine.fmt_time(3723.25) == "1:02:03.25"
    assert engine.fmt_time(-3) == "0:00.00"


def test_trim_range():
    assert engine.trim_range("start", 10, 0, 60) == (10, 60)
    assert engine.trim_range("end", 10, 0, 60) == (0, 50)
    assert engine.trim_range("range", 5, 20, 60) == (5, 20)
    for args in (("start", 60, 0, 60), ("end", 60, 0, 60), ("range", 5, 70, 60), ("bogus", 1, 2, 60),
                 ("start", float("nan"), 0, 60), ("start", -1, 0, 60), ("start", 1, 0, 0)):
        with pytest.raises(engine.BadInput):
            engine.trim_range(*args)
