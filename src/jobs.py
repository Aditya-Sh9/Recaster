"""Batch job manager: bounded, long-lived thread pools (created lazily, reused), progress, cancel.

Pools:  light  = images / pdf / pandoc   (min(4, cpu) workers)
        media  = ffmpeg                  (1-2 workers; GPU encoder sessions are limited)
        office = Word/Excel/PowerPoint   (1 worker; one private Office instance at a time)
Callbacks (on_progress, on_done) are invoked from worker threads; the UI marshals them.
"""
import os, time, threading, itertools, logging
from concurrent.futures import ThreadPoolExecutor

import engine
from common import short

log = logging.getLogger("hc.jobs")


def friendly_error(e):
    """One line a person can act on, without error codes or file paths."""
    kind = type(e).__name__
    if kind == "UnidentifiedImageError":
        return "This picture is damaged or not really a picture"
    if kind == "com_error":                      # Office: (code, text, (.., app, what happened, ..), ..)
        info = e.args[2] if len(e.args) > 2 else None
        what = info[2] if info and len(info) > 2 else None
        if what and what.strip():
            return what.strip().splitlines()[0][:90]
        return "Office couldn't open this file"
    if isinstance(e, PermissionError):
        return "No permission to save in this folder"
    if isinstance(e, MemoryError):
        return "Not enough memory for this file"
    if isinstance(e, OSError) and (e.errno == 28 or getattr(e, "winerror", None) == 112):
        return "The disk is full"
    text = str(e).strip()
    return text.splitlines()[-1][:90] if text else kind


class Batch:
    __slots__ = ("id", "items", "target", "token", "n", "done", "ok", "failed", "cancelled", "outputs",
                 "errors", "frac", "futures", "origin", "t0", "finished", "_last_emit", "bytes_in", "bytes_out", "recycled")

    def __init__(self, bid, items, origin):
        self.id = bid
        self.items = items              # [(src, target, opts)]
        self.target = items[0][1]
        self.token = engine.CancelToken()
        self.n = len(items)
        self.done = self.ok = self.failed = self.cancelled = 0
        self.outputs = []               # first output per item (for "show in folder")
        self.errors = []                # short messages, capped
        self.frac = {}                  # index -> fraction for running items
        self.futures = []
        self.origin = origin
        self.t0 = time.monotonic()
        self.finished = False
        self._last_emit = 0.0
        self.bytes_in = self.bytes_out = self.recycled = 0

    def overall(self):
        running = sum(self.frac.values())
        return min(1.0, (self.done + running) / self.n) if self.n else 1.0


class JobManager:
    def __init__(self, on_progress, on_done, workers):
        self.on_progress = on_progress
        self.on_done = on_done
        self.workers = workers          # callable -> {"light": n, "media": n, "office": 1}
        self.pools = {}
        self.batches = {}               # active only; removed when finished
        self.lock = threading.Lock()
        self.ids = itertools.count(1)

    def _pool(self, name):
        p = self.pools.get(name)
        if p is None:
            n = max(1, int(self.workers().get(name, 1)))
            p = self.pools[name] = ThreadPoolExecutor(max_workers=n, thread_name_prefix="job-" + name)
        return p

    def resize_pools(self):
        """Apply changed worker counts: idle pools are dropped and recreated on next use."""
        with self.lock:
            if self.batches:
                return False
            for p in self.pools.values():
                p.shutdown(wait=False)
            self.pools.clear()
            return True

    def active_jobs(self):
        with self.lock:
            return sum(b.n - b.done for b in self.batches.values())

    def active_batches(self):
        with self.lock:
            return list(self.batches.values())

    def submit(self, items, origin="hover"):
        b = Batch(next(self.ids), items, origin)
        with self.lock:
            self.batches[b.id] = b
            for i, (src, target, opts) in enumerate(items):
                f = self._pool(engine.pool_for(src, target)).submit(self._work, b, i, src, target, opts)
                f.add_done_callback(lambda fut, b=b, i=i: self._cancelled_cb(fut, b, i))
                b.futures.append(f)
        log.debug("batch %d submitted n=%d target=%s origin=%s", b.id, b.n, b.target, origin)
        self._emit_progress(b, force=True)
        return b

    def cancel(self, bid):
        with self.lock:
            b = self.batches.get(bid)
        if not b:
            return
        log.debug("batch %d cancel", bid)
        b.token.cancel()
        for f in b.futures:
            f.cancel()  # not-yet-started items never run; _cancelled_cb accounts for them

    def cancel_all(self):
        for b in self.active_batches():
            self.cancel(b.id)

    def shutdown(self):
        self.cancel_all()
        for p in list(self.pools.values()):
            p.shutdown(wait=True, cancel_futures=True)

    # --- worker side ---
    def _work(self, b, i, src, target, opts):
        outs, err, cancelled = [], None, False
        size_in, size_out, recycled = 0, 0, False
        try:
            if b.token.cancelled:
                cancelled = True
            else:
                b.frac[i] = 0.0

                def prog(f):
                    b.frac[i] = max(0.0, min(1.0, float(f)))
                    self._emit_progress(b)
                try:
                    size_in = os.path.getsize(src)
                except OSError:
                    pass
                outs = engine.convert(src, target, prog, b.token, opts)
                if outs:
                    size_out = engine.output_size(outs)
                    first = engine.first_file(outs)
                    if first and opts and opts.get("recycle") and not target.startswith("a:") and not b.token.cancelled:
                        ext_in = os.path.splitext(src)[1].lower().lstrip(".")
                        if engine.loses_content(ext_in, target) or b.token.lost_something():
                            b.token.note("Original kept: the new file doesn't have everything")
                        else:
                            recycled = engine.recycle_original(src, first)
        except engine.Cancelled:
            cancelled = True
        except engine.BadInput as e:
            err = str(e)[:90]
        except BaseException as e:  # nothing may escape a worker
            err = friendly_error(e)
            log.error("job failed (%s -> %s): %s", short(src), target, type(e).__name__, exc_info=True)
        finally:
            b.frac.pop(i, None)
        self._finish_item(b, outs, err, cancelled or b.token.cancelled and not outs, size_in, size_out, recycled)

    def _cancelled_cb(self, fut, b, i):
        if fut.cancelled():
            self._finish_item(b, [], None, True)

    def _finish_item(self, b, outs, err, cancelled, size_in=0, size_out=0, recycled=False):
        with self.lock:
            b.done += 1
            if outs:
                b.ok += 1
                b.outputs.append(outs[0])
                b.bytes_in += size_in
                b.bytes_out += size_out
                b.recycled += 1 if recycled else 0
            elif cancelled:
                b.cancelled += 1
            else:
                b.failed += 1
                if err and len(b.errors) < 5:
                    b.errors.append(err)
            last = b.done >= b.n and not b.finished
            if last:
                b.finished = True
                self.batches.pop(b.id, None)
                b.futures = []
        self._emit_progress(b, force=True)
        if last:
            log.debug("batch %d done ok=%d failed=%d cancelled=%d %.2fs", b.id, b.ok, b.failed, b.cancelled,
                      time.monotonic() - b.t0)
            try:
                self.on_done(b)
            except Exception:
                log.error("on_done failed", exc_info=True)

    def _emit_progress(self, b, force=False):
        now = time.monotonic()
        if not force and now - b._last_emit < 0.1:
            return
        b._last_emit = now
        try:
            self.on_progress(b)
        except Exception:
            log.error("on_progress failed", exc_info=True)
