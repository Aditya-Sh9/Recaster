"""The bitrate maths behind "make it fit under N MB" (extras.video_plan), without running ffmpeg."""
import pytest
from hypothesis import given, strategies as st

import extras

MB = extras.MB
limits = st.integers(min_value=1 * MB, max_value=2000 * MB)
durations = st.floats(min_value=1, max_value=3 * 3600)


@given(limit=limits, dur=durations, audio=st.booleans())
def test_the_planned_file_always_fits(limit, dur, audio):
    try:
        v, a, _ = extras.video_plan(limit, dur, audio)
    except RuntimeError:
        return                                  # "too long to fit" is a valid answer
    assert (v + a) * 1000 / 8 * dur <= limit


@given(limit=limits, dur=durations)
def test_no_audio_track_means_no_audio_budget(limit, dur):
    try:
        assert extras.video_plan(limit, dur, False)[1] == 0
    except RuntimeError:
        pass


@given(dur=durations, small=limits, extra=st.integers(0, 500 * MB))
def test_a_bigger_limit_never_gives_a_smaller_picture(dur, small, extra):
    try:
        low = extras.video_plan(small, dur, True)
    except RuntimeError:
        return
    assert extras.video_plan(small + extra, dur, True)[2] >= low[2]


@pytest.mark.parametrize("seconds,height", [(30, 1080), (60, 720), (120, 540), (240, 480), (400, 360)])
def test_discord_clip_heights(seconds, height):
    assert extras.video_plan(extras.DISCORD_LIMIT, seconds, True)[2] == height


def test_short_clip_is_capped_so_it_does_not_balloon():
    assert extras.video_plan(2000 * MB, 5, True)[0] == 12000


def test_too_long_says_how_long_and_how_small():
    with pytest.raises(RuntimeError, match=r"Too long to fit 1\.0 MB \(60 min\)"):
        extras.video_plan(1 * MB, 3600, True)


def test_refuses_rather_than_make_an_unwatchable_video():
    assert extras.video_plan(1 * MB, 80, True)[0] == 62
    with pytest.raises(RuntimeError):
        extras.video_plan(1 * MB, 85, True)


def test_a_retry_asks_for_less():
    first = extras.video_plan(10 * MB, 60, True)
    assert extras.video_plan(10 * MB, 60, True, factor=0.8)[0] < first[0]
