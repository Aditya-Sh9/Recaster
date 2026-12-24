"""Rules that must hold for any input. Hypothesis invents the inputs and shrinks failures to the smallest one."""
import re

import pytest
from hypothesis import example, given, strategies as st

import engine
import extras
import sheets


@given(st.floats(min_value=0, max_value=99 * 3600, allow_nan=False))
@example(59.999)
@example(3599.999)
def test_a_time_we_show_can_be_typed_back(sec):
    assert engine.parse_time(engine.fmt_time(sec)) == pytest.approx(sec, abs=0.006)


@given(st.text(max_size=30))
def test_parsers_reject_junk_with_badinput_only(text):
    for parse in (engine.parse_time, extras.parse_size, extras.parse_pages):
        try:
            parse(text)
        except engine.BadInput:
            pass


@given(st.lists(st.integers(1, 300), min_size=1, max_size=20))
def test_picked_pages_keep_their_order_without_repeats(pages):
    got = extras.parse_pages(", ".join(map(str, pages)), count=300)
    assert got == [p - 1 for p in dict.fromkeys(pages)]


@pytest.mark.parametrize("text,expected", [("1,5 MB", 1_500_000), ("1,500 KB", 1_500_000), ("1,500 MB", 1_500_000_000)])
def test_comma_can_be_a_decimal_or_a_thousands_mark(text, expected):
    assert extras.parse_size(text) == expected


@given(st.from_regex(r"-?[0-9]{1,18}(\.[0-9]{1,6})?", fullmatch=True))
@example("-0")
@example("007")
@example("12345678901234567")      # Excel keeps only 15 digits, so this has to stay text
@example("1.50")
def test_a_csv_number_never_changes_on_its_way_to_excel(typed):
    value = sheets.cell(typed)
    if isinstance(value, float):
        shown = repr(value)
        assert (shown[:-2] if shown.endswith(".0") else shown) == typed
    else:
        assert value == "'" + typed


@given(st.sampled_from("=+-@"), st.text(max_size=40))
def test_a_csv_formula_is_never_handed_over_live(first, rest):
    value = sheets.cell(first + rest)
    assert isinstance(value, float) or value.startswith("'")


@given(st.binary(max_size=400))
def test_metadata_stripper_survives_any_bytes(junk):
    for data in (junk, b"\xff\xd8" + junk):
        out = extras.strip_jpeg(data)
        assert out is None or (out.startswith(b"\xff\xd8") and out.endswith(b"\xff\xd9") and len(out) <= len(data))


@given(st.binary(max_size=200).filter(lambda b: b"\xff" not in b))
def test_no_comment_or_exif_block_survives(secret):
    block = lambda marker, body: b"\xff" + marker + (len(body) + 2).to_bytes(2, "big") + body
    picture = block(b"\xda", b"scan") + b"PIXELS" + b"\xff\xd9"
    data = b"\xff\xd8" + block(b"\xe1", b"Exif\0\0" + secret) + block(b"\xfe", secret) + picture + secret
    assert extras.strip_jpeg(data) == b"\xff\xd8" + picture


@given(st.from_regex(r"[a-z]{1,6}", fullmatch=True), st.text(max_size=12))
def test_only_listed_formats_are_allowed(ext, target):
    if engine.is_allowed(ext, target):
        assert target in engine.targets_for(ext) or target in engine.actions_for(ext)
        assert re.fullmatch(r"(a:)?[a-z0-9]{1,7}", target)
