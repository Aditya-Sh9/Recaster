"""Small persistent state in %LOCALAPPDATA%\\Recaster: target pick counts (smart chip order) and settings.
Both files are bounded (only allow-listed extensions/targets are stored) and written atomically."""
import os, logging

import engine
from common import APPDIR, read_json, atomic_write_json

log = logging.getLogger("hc.prefs")
PREFS = os.path.join(APPDIR, "prefs.json")
SETTINGS = os.path.join(APPDIR, "settings.json")

DEFAULTS = {
    "hover_enabled": True,
    "notify": "smart",          # smart | always | never
    "thumbnails": True,
    "image_workers": min(4, os.cpu_count() or 2),
    "video_workers": 1,
    "compress_crf": 28,
    "trim_precise": False,
    "after_convert": "keep",    # keep | recycle (original to the Recycle Bin after a successful conversion)
    "update_check": False,      # the only thing that ever uses the network (updates.py); the user turns it on
}
LIMITS = {"image_workers": (1, max(1, min(8, os.cpu_count() or 2))), "video_workers": (1, 2), "compress_crf": (18, 35)}


class Prefs:
    def __init__(self):
        raw = read_json(PREFS, {})
        counts = raw.get("counts", {}) if isinstance(raw.get("counts"), dict) else {}
        self.counts = {}
        for ext, d in counts.items():
            if isinstance(ext, str) and isinstance(d, dict) and len(ext) <= 8:
                ok = {t: int(c) for t, c in d.items()
                      if isinstance(c, int) and 0 < c < 10 ** 6 and engine.is_allowed(ext, t)}
                if ok:
                    self.counts[ext] = ok
        s = read_json(SETTINGS, {})
        self.settings = dict(DEFAULTS)
        for k, v in s.items():
            if k in DEFAULTS and type(v) is type(DEFAULTS[k]):
                if k in LIMITS:
                    lo, hi = LIMITS[k]
                    v = max(lo, min(hi, v))
                if k == "notify" and v not in ("smart", "always", "never"):
                    continue
                if k == "after_convert" and v not in ("keep", "recycle"):
                    continue
                self.settings[k] = v

    def get(self, k):
        return self.settings.get(k, DEFAULTS.get(k))

    def set_settings(self, new):
        for k, v in new.items():
            if k in DEFAULTS:
                self.settings[k] = v
        try:
            atomic_write_json(SETTINGS, self.settings)
        except OSError:
            log.error("could not save settings", exc_info=True)

    def order(self, ext, targets):
        """Most-picked first; ties keep the engine's default order."""
        c = self.counts.get(ext.lower(), {})
        if not c:
            return list(targets)
        idx = {t: i for i, t in enumerate(targets)}
        return sorted(targets, key=lambda t: (-c.get(t, 0), idx[t]))

    def top(self, ext, available, defaults, n=4):
        """The "Most used" tab: what you pick most for this file type, topped up with sensible defaults."""
        c = self.counts.get(ext.lower(), {})
        used = sorted((t for t in available if c.get(t)), key=lambda t: -c[t])
        out = used[:n]
        for t in defaults:
            if len(out) >= n:
                break
            if t in available and t not in out:
                out.append(t)
        return out

    def record(self, exts, target):
        changed = False
        for ext in set(e.lower() for e in exts):
            if engine.is_allowed(ext, target):
                d = self.counts.setdefault(ext, {})
                d[target] = min(d.get(target, 0) + 1, 10 ** 6 - 1)
                changed = True
        if changed:
            try:
                atomic_write_json(PREFS, {"v": 1, "counts": self.counts})
            except OSError:
                log.error("could not save prefs", exc_info=True)
