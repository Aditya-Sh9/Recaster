"""JobManager: a batch must always finish exactly once, with counts that add up, whatever the jobs do."""
import errno
import threading

import pytest

import engine
import jobs


class Harness:
    """A JobManager whose conversions are replaced by `behaviour(src, progress, token)`."""

    def __init__(self, monkeypatch, behaviour, workers=1):
        self.finished = []
        self.progress = []
        self.done = threading.Event()
        monkeypatch.setattr(engine, "convert",
                            lambda src, target, prog, token, opts: behaviour(src, prog, token))
        self.jm = jobs.JobManager(lambda b: self.progress.append(b.overall()), self._on_done,
                                  lambda: {"light": workers, "media": 1, "office": 1})

    def _on_done(self, batch):
        self.finished.append(batch)
        self.done.set()

    def submit(self, *names):
        return self.jm.submit([(n, "jpg", {}) for n in names])

    def result(self):
        assert self.done.wait(10), "the batch never finished"
        self.jm.shutdown()
        assert len(self.finished) == 1, "on_done must fire exactly once"
        return self.finished[0]


def test_mixed_results_are_counted_separately(monkeypatch):
    def behaviour(src, prog, token):
        if src == "bad.png":
            raise engine.BadInput("Image too large")
        if src == "crash.png":
            raise RuntimeError("boom")
        return [src + ".jpg"]

    h = Harness(monkeypatch, behaviour, workers=3)
    h.submit("a.png", "bad.png", "crash.png", "b.png")
    b = h.result()

    assert (b.ok, b.failed, b.cancelled, b.done) == (2, 2, 0, 4)
    assert sorted(b.outputs) == ["a.png.jpg", "b.png.jpg"]
    assert sorted(b.errors) == ["Image too large", "boom"]


def test_one_failure_does_not_stop_the_rest(monkeypatch):
    def behaviour(src, prog, token):
        if src == "first.png":
            raise MemoryError()
        return [src]

    h = Harness(monkeypatch, behaviour)
    h.submit("first.png", "second.png")
    b = h.result()

    assert b.ok == 1 and b.outputs == ["second.png"]
    assert b.errors == ["Not enough memory for this file"]


def test_cancel_stops_the_running_job_and_the_queued_ones(monkeypatch):
    running = threading.Event()
    started = []

    def behaviour(src, prog, token):
        started.append(src)
        running.set()
        while not token.cancelled:
            threading.Event().wait(0.005)
        raise engine.Cancelled()

    h = Harness(monkeypatch, behaviour, workers=1)
    batch = h.submit("a.png", "b.png", "c.png")
    assert running.wait(5)
    h.jm.cancel(batch.id)
    b = h.result()

    assert started == ["a.png"], "queued files must never start after a cancel"
    assert (b.ok, b.failed, b.cancelled, b.done) == (0, 0, 3, 3)
    assert b.errors == [], "cancelling is not an error"


def test_file_finished_before_the_cancel_still_counts(monkeypatch):
    second = threading.Event()

    def behaviour(src, prog, token):
        if src == "quick.png":
            return ["quick.jpg"]
        second.set()
        while not token.cancelled:
            threading.Event().wait(0.005)
        raise engine.Cancelled()

    h = Harness(monkeypatch, behaviour)
    batch = h.submit("quick.png", "slow.png")
    assert second.wait(5)
    h.jm.cancel(batch.id)
    b = h.result()

    assert (b.ok, b.cancelled) == (1, 1) and b.outputs == ["quick.jpg"]


def test_error_list_is_capped_but_the_count_is_not(monkeypatch):
    def behaviour(src, prog, token):
        raise engine.BadInput("no")

    h = Harness(monkeypatch, behaviour)
    h.submit(*[f"{i}.png" for i in range(9)])
    b = h.result()

    assert b.failed == 9 and len(b.errors) == 5


def test_progress_stays_between_0_and_1_and_ends_at_1(monkeypatch):
    seen = []

    def behaviour(src, prog, token):
        for reported in (-3, 42):          # ffmpeg can report past the end
            prog(reported)
            seen.append(h.jm.active_batches()[0].overall())
        return [src]

    h = Harness(monkeypatch, behaviour)
    h.submit("a.png", "b.png")
    h.result()

    assert seen == [0.0, 0.5, 0.5, 1.0], "one of two files can never count for more than half"
    assert h.progress[-1] == 1.0


def test_a_broken_progress_callback_does_not_fail_the_job(monkeypatch):
    h = Harness(monkeypatch, lambda src, prog, token: [src])

    def explode(_batch):
        raise RuntimeError("popup already closed")
    h.jm.on_progress = explode
    h.submit("a.png")

    assert h.result().ok == 1


def test_pools_are_not_resized_while_work_is_running(monkeypatch):
    running, release = threading.Event(), threading.Event()

    def behaviour(src, prog, token):
        running.set()
        release.wait(5)
        return [src]

    h = Harness(monkeypatch, behaviour)
    h.submit("a.png")
    assert running.wait(5)
    assert h.jm.active_jobs() == 1
    assert h.jm.resize_pools() is False
    release.set()
    assert h.done.wait(5)
    assert h.jm.active_jobs() == 0
    assert h.jm.resize_pools() is True
    h.jm.shutdown()


# ---------------- messages people actually see ----------------
class com_error(Exception):
    """Same class name and argument layout as pywin32's com_error, which is what friendly_error looks at."""


@pytest.mark.parametrize("error,expected", [
    (PermissionError(13, "Access is denied", r"C:\Users\me\secret.png"), "No permission to save in this folder"),
    (MemoryError(), "Not enough memory for this file"),
    (OSError(errno.ENOSPC, "No space left on device"), "The disk is full"),
    (com_error(-2147352567, "Exception occurred.", (0, "Word", "The file is locked.\r\nTry later", None), None),
     "The file is locked."),
    (com_error(-2147352567, "Exception occurred.", None, None), "Office couldn't open this file"),
    (ValueError(), "ValueError"),
])
def test_friendly_error(error, expected):
    assert jobs.friendly_error(error) == expected


def test_friendly_error_is_short_enough_for_the_popup():
    assert len(jobs.friendly_error(RuntimeError("x" * 500))) == 90
