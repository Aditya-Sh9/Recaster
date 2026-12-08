"""Recaster engine: conversion logic, no UI. Everything runs locally.

Public API:
  targets_for(ext) / actions_for(ext) / label(target) / category(target)
  is_allowed(ext, target)                       -- allow-list check (used by IPC/--convert)
  validate_source(path) -> normalized path      -- raises BadInput
  convert(src, target, progress, token, opts)   -- returns list of created output paths
  CancelToken                                   -- cancel() kills our subprocesses / Office instance
  parse_time(text) / fmt_time(sec) / probe_duration(src)

Heavy libraries (Pillow, pillow_heif, pypdfium2, pythoncom/win32com) are imported lazily inside
the code paths that need them.
"""
import os, re, json, stat, time, ctypes, tempfile, threading, subprocess, uuid
from ctypes import wintypes

from common import find_exe, log, short

CREATE_NO_WINDOW = 0x08000000
kernel32 = ctypes.windll.kernel32
user32 = ctypes.windll.user32


class BadInput(ValueError):
    pass


class Cancelled(Exception):
    pass


# ---------------- format tables ----------------
VIDEO = {"mp4", "mkv", "mov", "webm", "avi", "m4v", "flv", "wmv", "ts"}
AUDIO = {"mp3", "wav", "flac", "ogg", "m4a", "aac", "opus", "wma"}
IMAGE = {"jpg", "jpeg", "png", "webp", "bmp", "tiff", "tif", "gif", "heic", "heif", "ico"}
DOC_WORD = {"docx", "doc", "rtf", "odt"}
DOC_PPT = {"pptx", "ppt"}
DOC_XLS = {"xlsx", "xls", "csv"}
PANDOC_IN = {"md": "markdown", "markdown": "markdown", "html": "html", "htm": "html", "epub": "epub",
             "odt": "odt", "docx": "docx", "rtf": "rtf"}
PANDOC_OUT = {"md": "markdown", "html": "html", "docx": "docx", "txt": "plain", "rtf": "rtf",
              "epub": "epub", "odt": "odt"}
WORD_SAVE = {"pdf": 17, "txt": 2, "docx": 16, "rtf": 6, "odt": 23}

ACTION_LABELS = {"a:trim": "Trim", "a:audio": "MP3 audio", "a:compress": "Compress",
                 "a:wa": "WhatsApp ≤16MB", "a:1080": "1080p", "a:720": "720p", "a:480": "480p"}
VIDEO_ACTIONS = ["a:trim", "a:audio", "a:compress", "a:wa", "a:1080", "a:720", "a:480"]
AUDIO_ACTIONS = ["a:trim"]
MENU_EXCLUDED = {"a:trim"}  # needs user input; the right-click menu opens the trim panel instead


def _com_registered(progid):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + r"\CLSID"):
            return True
    except OSError:
        return False


HAS_WORD = _com_registered("Word.Application")
HAS_EXCEL = _com_registered("Excel.Application")
HAS_PPT = _com_registered("PowerPoint.Application")


def _has_module(name):
    import importlib.util
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


HAS_HEIF = _has_module("pillow_heif")  # optional: a build without pillow-heif simply has no HEIC input


def pandoc():
    return find_exe("pandoc")


def pdf_engine():
    """A PDF engine pandoc can drive, if one is installed (none is required)."""
    for e in ("typst", "tectonic", "xelatex", "pdflatex", "wkhtmltopdf", "weasyprint"):
        if find_exe(e):
            return find_exe(e)
    return None


def _base_targets():
    T = {}
    for e in VIDEO:
        T[e] = [t for t in ("mp4", "mkv", "mov", "webm", "gif", "mp3", "wav") if t != e]
    T["gif"] = ["mp4", "webm", "mkv", "png", "webp"]
    for e in AUDIO:
        T[e] = [t for t in ("mp3", "wav", "flac", "ogg", "m4a", "opus") if t != e]
    for e in ("bmp", "tiff", "tif", "ico") + (("heic", "heif") if HAS_HEIF else ()):
        T[e] = ["png", "jpg", "webp", "pdf", "gif"]
    for e in ("jpg", "jpeg"):
        T[e] = ["png", "webp", "pdf", "gif", "bmp"]
    T["png"] = ["jpg", "webp", "pdf", "gif", "ico"]
    T["webp"] = ["png", "jpg", "pdf", "gif"]
    T["pdf"] = ["png", "jpg", "txt"]  # + docx when pandoc is present (see targets_for)
    if HAS_WORD:
        for e in DOC_WORD:
            T[e] = [t for t in ("pdf", "txt", "docx", "odt", "rtf") if t != e]
        T["txt"] = ["pdf", "docx"]
    if HAS_PPT:
        for e in DOC_PPT:
            T[e] = ["pdf"]
    if HAS_EXCEL:
        T["csv"] = ["pdf", "xlsx"]
        T["xlsx"] = ["pdf", "csv"]
        T["xls"] = ["pdf", "xlsx", "csv"]
    return T


_BASE = _base_targets()


def targets_for(ext):
    ext = ext.lower().lstrip(".")
    out = list(_BASE.get(ext, []))
    if ext == "pdf" and pandoc():
        out.append("docx")
    if ext in PANDOC_IN and pandoc():
        for t in PANDOC_OUT:
            if t != ext and not (ext in ("md", "markdown") and t == "md") and \
                    not (ext in ("html", "htm") and t == "html") and t not in out:
                out.append(t)
        if "pdf" not in out and (pdf_engine() or HAS_WORD):
            out.insert(1, "pdf")
    return out


def actions_for(ext):
    ext = ext.lower().lstrip(".")
    if ext in VIDEO:
        return list(VIDEO_ACTIONS)
    if ext in AUDIO:
        return list(AUDIO_ACTIONS)
    return []


def is_allowed(ext, target):
    return isinstance(target, str) and (target in targets_for(ext) or target in actions_for(ext))


def label(target):
    return ACTION_LABELS.get(target) or target.upper()


CATS = {"image": {"png", "jpg", "jpeg", "webp", "bmp", "gif", "ico", "tiff", "heic"},
        "video": VIDEO, "audio": AUDIO, "pdf": {"pdf"}, "data": {"xlsx", "xls", "csv"},
        "doc": {"docx", "doc", "rtf", "odt", "txt", "md", "html", "epub", "pptx", "ppt"}}


def category(target_or_ext):
    if target_or_ext.startswith("a:"):
        return "action"
    for c, s in CATS.items():
        if target_or_ext in s:
            return c
    return "doc"


def pool_for(src, target):
    """Which bounded worker pool a job should run in."""
    ext = os.path.splitext(src)[1].lower().lstrip(".")
    if target.startswith("a:") or ext in VIDEO | AUDIO or (ext == "gif" and target not in ("png", "pdf", "jpg", "webp")):
        return "media"
    if ext in DOC_PPT | DOC_XLS or _uses_word(ext, target):
        return "office"
    return "light"


def _uses_word(ext, target):
    if ext == "pdf":
        return False
    if ext in DOC_WORD | {"txt"}:
        return target in WORD_SAVE and HAS_WORD
    if ext in PANDOC_IN and target == "pdf" and not pdf_engine():
        return True
    return False


# ---------------- input validation ----------------
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
# reparse tags that are ordinary files in practice: OneDrive/cloud placeholders, dedup, WOF-compressed
_OK_TAGS = {0x80000013, 0x80000017}
_LOCAL_DRIVES = {2, 3, 6}  # removable, fixed, ramdisk
_EXT_RE = re.compile(r"^[a-z0-9]{1,5}$")


def _tag_ok(tag):
    return tag in _OK_TAGS or (tag & 0xFFFF0FFF) == 0x9000001A


def validate_source(path):
    """Reject anything that isn't a plain regular file on a local drive. Returns a normalized path."""
    if not isinstance(path, str) or not (3 <= len(path) <= 32000) or "\x00" in path:
        raise BadInput("Invalid path")
    if path.startswith(("\\\\", "//")):
        raise BadInput("Only files on local drives")
    if not os.path.isabs(path):
        raise BadInput("Path must be absolute")
    p = os.path.normpath(path)
    drive = os.path.splitdrive(p)[0]
    if len(drive) != 2 or drive[1] != ":" or ":" in p[2:]:
        raise BadInput("Invalid path")  # also blocks alternate data streams (file:stream)
    if kernel32.GetDriveTypeW(drive + "\\") not in _LOCAL_DRIVES:
        raise BadInput("Only files on local drives")
    try:
        st = os.lstat(p)
    except OSError:
        raise BadInput("File not found")
    if not stat.S_ISREG(st.st_mode):
        raise BadInput("Not a regular file")
    if st.st_file_attributes & FILE_ATTRIBUTE_REPARSE_POINT and not _tag_ok(getattr(st, "st_reparse_tag", 0)):
        raise BadInput("Links/reparse points are not converted")
    folder = os.path.dirname(p)
    real = os.path.realpath(p)
    if os.path.normcase(os.path.dirname(real)) != os.path.normcase(os.path.realpath(folder)):
        raise BadInput("File resolves outside its folder")
    return p


def reserve_output(folder, stem, ext, created):
    """Atomically create a new empty output file (never overwrites). Appends it to `created`."""
    if not _EXT_RE.match(ext):
        raise BadInput("Bad output extension")
    stem = stem[:150].rstrip(" .") or "output"
    for n in range(0, 10000):
        name = f"{stem}.{ext}" if n == 0 else f"{stem} ({n}).{ext}"
        p = os.path.join(folder, name)
        if os.path.normcase(os.path.dirname(os.path.abspath(p))) != os.path.normcase(folder):
            raise BadInput("Output escapes the folder")
        try:
            fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_BINARY, 0o600)
        except FileExistsError:
            continue
        os.close(fd)
        created.append(p)
        return p
    raise RuntimeError("Could not find a free output name")


# ---------------- cancellation ----------------
PROCESS_TERMINATE, SYNCHRONIZE, PROCESS_QUERY_LIMITED = 0x0001, 0x00100000, 0x1000


def _kill_pid(pid):
    h = kernel32.OpenProcess(PROCESS_TERMINATE | SYNCHRONIZE, False, pid)
    if h:
        try:
            kernel32.TerminateProcess(h, 1)
            kernel32.WaitForSingleObject(h, 3000)
        finally:
            kernel32.CloseHandle(h)


def _wait_pid(pid, ms):
    """True if the process has exited (or is gone) within ms."""
    h = kernel32.OpenProcess(SYNCHRONIZE, False, pid)
    if not h:
        return True
    try:
        return kernel32.WaitForSingleObject(h, ms) == 0
    finally:
        kernel32.CloseHandle(h)


class CancelToken:
    """Shared by all jobs of one batch. cancel() kills only processes registered here."""

    def __init__(self):
        self.cancelled = False
        self.notes = []  # short user-facing remarks (bounded)
        self._lock = threading.Lock()
        self._procs = set()
        self._pids = set()

    def note(self, text):
        with self._lock:
            if text not in self.notes and len(self.notes) < 3:
                self.notes.append(text)

    def check(self):
        if self.cancelled:
            raise Cancelled()

    def add_proc(self, p):
        with self._lock:
            self._procs.add(p)
            dead = self.cancelled
        if dead:
            self._kill_proc(p)

    def drop_proc(self, p):
        with self._lock:
            self._procs.discard(p)

    def add_pid(self, pid):
        with self._lock:
            self._pids.add(pid)
            dead = self.cancelled
        if dead:
            _kill_pid(pid)

    def drop_pid(self, pid):
        with self._lock:
            self._pids.discard(pid)

    @staticmethod
    def _kill_proc(p):
        try:
            if p.poll() is None:
                p.kill()
        except Exception:
            pass

    def cancel(self):
        with self._lock:
            self.cancelled = True
            procs, pids = list(self._procs), list(self._pids)
        for p in procs:
            self._kill_proc(p)
        for pid in pids:
            _kill_pid(pid)


def _run(cmd, token, timeout=3600, on_line=None):
    """Run a tool (argument list, never a shell). stderr goes to a temp file (no pipe deadlock).
    Returns (rc, last stderr line). Killed + waited on cancel/timeout; pipes always closed."""
    token.check()
    with tempfile.TemporaryFile() as errf:
        p = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE if on_line else subprocess.DEVNULL,
                             stderr=errf, creationflags=CREATE_NO_WINDOW, cwd=os.path.dirname(cmd[0]))
        token.add_proc(p)
        t0 = time.monotonic()
        try:
            if on_line:
                for raw in p.stdout:
                    on_line(raw.decode("utf-8", "replace"))
                    if time.monotonic() - t0 > timeout:
                        p.kill()
            rc = p.wait(timeout=max(1, timeout - (time.monotonic() - t0)))
        except subprocess.TimeoutExpired:
            p.kill()
            rc = p.wait()
        finally:
            if p.poll() is None:
                p.kill()
                p.wait()
            if p.stdout:
                p.stdout.close()
            token.drop_proc(p)
        token.check()
        errf.seek(0)
        lines = [l for l in errf.read()[-4000:].decode("utf-8", "replace").splitlines() if l.strip()]
    return rc, (lines[0].strip() if lines else "")  # ffmpeg/pandoc put the cause first


# ---------------- ffmpeg ----------------
_HW = None
_HW_LOCK = threading.Lock()
BAD_DEMUXERS = {"hls", "applehttp", "concat", "ffconcat", "dash", "tee", "image2", "image2pipe", "lavfi", "sdp", "rtsp"}


def ffmpeg():
    p = find_exe("ffmpeg")
    if not p:
        raise RuntimeError("ffmpeg not found")
    return p


def has_nvenc():
    global _HW
    with _HW_LOCK:
        if _HW is None:
            try:
                out = subprocess.run([ffmpeg(), "-hide_banner", "-encoders"], capture_output=True, text=True,
                                     timeout=20, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW).stdout
                _HW = "h264_nvenc" in out
                if _HW:  # encoder compiled in != usable GPU; do a 1-frame test encode
                    r = subprocess.run([ffmpeg(), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                                        "color=s=256x256:d=0.1", "-frames:v", "1", "-c:v", "h264_nvenc", "-f", "null", "-"],
                                       capture_output=True, timeout=20, stdin=subprocess.DEVNULL,
                                       creationflags=CREATE_NO_WINDOW)
                    _HW = r.returncode == 0
            except Exception:
                _HW = False
    return _HW


def probe(src):
    """-> (duration seconds, {codec_type: codec_name}, video height, format_name). Headers only."""
    fp = find_exe("ffprobe")
    if not fp:
        raise RuntimeError("ffprobe not found")
    r = subprocess.run([fp, "-v", "error", "-protocol_whitelist", "file", "-show_entries",
                        "format=duration,format_name:stream=codec_type,codec_name,height", "-of", "json", "-i", src],
                       capture_output=True, timeout=60, stdin=subprocess.DEVNULL, creationflags=CREATE_NO_WINDOW)
    try:
        j = json.loads(r.stdout.decode("utf-8", "replace") or "{}")
    except ValueError:
        j = {}
    fmt = j.get("format", {}) or {}
    fname = str(fmt.get("format_name", ""))
    if set(fname.split(",")) & BAD_DEMUXERS:
        raise BadInput("Unsupported container (playlist/sequence files are refused)")
    try:
        dur = float(fmt.get("duration", 0) or 0)
    except ValueError:
        dur = 0.0
    codecs, height = {}, 0
    for s in j.get("streams", []) or []:
        ct = s.get("codec_type")
        if ct and ct not in codecs:
            codecs[ct] = s.get("codec_name")
            if ct == "video":
                height = int(s.get("height") or 0)
    return dur, codecs, height, fname


def probe_duration(src):
    return probe(validate_source(src))[0]


def _ffmpeg(inargs, src, outargs, dst, duration, progress, token):
    cmd = [ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-progress", "pipe:1", "-nostats",
           "-protocol_whitelist", "file,pipe"] + inargs + ["-i", src] + outargs + [dst]

    def line(s):
        if s.startswith("out_time_us=") and duration > 0:
            try:
                progress(min(0.99, int(s.split("=", 1)[1]) / 1e6 / duration))
            except ValueError:
                pass
    rc, err = _run(cmd, token, on_line=line)
    if rc != 0:
        raise RuntimeError(err[-120:] or "ffmpeg failed")


def _vcodec(quality=23):
    if has_nvenc():
        return ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", str(quality), "-b:v", "0", "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(quality), "-pix_fmt", "yuv420p"]


EVEN = "scale=trunc(iw/2)*2:trunc(ih/2)*2"
AUDIO_ENC = {"mp3": ["-c:a", "libmp3lame", "-q:a", "2"], "wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"],
             "ogg": ["-c:a", "libvorbis", "-q:a", "5"], "m4a": ["-c:a", "aac", "-b:a", "192k"],
             "opus": ["-c:a", "libopus", "-b:a", "128k"], "aac": ["-c:a", "aac", "-b:a", "192k"],
             "wma": ["-c:a", "wmav2", "-b:a", "192k"]}
VP9 = ["-c:v", "libvpx-vp9", "-deadline", "realtime", "-cpu-used", "8", "-row-mt", "1", "-crf", "32", "-b:v", "0",
       "-pix_fmt", "yuv420p"]


def conv_media(src, ext_in, ext_out, dst, progress, token):
    dur, codecs, _, _ = probe(src)
    v, a = codecs.get("video"), codecs.get("audio")
    run = lambda outargs, d=dur: _ffmpeg([], src, outargs, dst, d, progress, token)
    if ext_out in AUDIO_ENC:
        if not a:
            raise RuntimeError("No audio track")
        return run(["-vn", "-sn", "-dn"] + AUDIO_ENC[ext_out])
    if ext_out == "gif":
        vf = "fps=15,scale='min(480,iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=5"
        return run(["-an", "-vf", vf, "-loop", "0"])
    if ext_in == "gif" and ext_out in ("png", "webp"):
        if ext_out == "png":
            return run(["-frames:v", "1"], 0)
        return run(["-loop", "0"])
    if ext_in == "gif":
        return run(["-an", "-vf", EVEN] + (VP9 if ext_out == "webm" else _vcodec())
                   + (["-movflags", "+faststart"] if ext_out in ("mp4", "mov") else []))
    ok_v = v in ("h264", "hevc", "av1", "mpeg4")
    if ext_out == "mkv":
        return run(["-map", "0", "-c", "copy"])
    if ext_out in ("mp4", "mov") and ok_v and a in (None, "aac", "mp3", "ac3", "alac"):
        return run(["-map", "0:v:0", "-map", "0:a?", "-c", "copy", "-movflags", "+faststart"])
    if ext_out in ("mp4", "mov"):
        vargs = ["-c:v", "copy"] if v == "h264" else _vcodec()
        return run(["-map", "0:v:0", "-map", "0:a?"] + vargs + ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"])
    if ext_out == "webm":
        return run(VP9 + ["-c:a", "libopus"])
    return run([])


# ---------- video/audio actions ----------
def _scale_h(h):
    return ["-vf", f"scale=-2:'trunc(min({h},ih)/2)*2'"]


def act_resize(src, h, dst, progress, token):
    dur, codecs, _, _ = probe(src)
    if not codecs.get("video"):
        raise RuntimeError("No video track")
    _ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?"] + _scale_h(h) + _vcodec(23) +
            ["-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart"], dst, dur, progress, token)


def act_compress(src, crf, dst, progress, token):
    dur, codecs, _, _ = probe(src)
    if not codecs.get("video"):
        raise RuntimeError("No video track")
    if has_nvenc():
        v = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", str(crf + 2), "-b:v", "0", "-pix_fmt", "yuv420p"]
    else:
        v = ["-c:v", "libx264", "-preset", "faster", "-crf", str(crf), "-pix_fmt", "yuv420p"]
    _ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?", "-vf", EVEN] + v +
            ["-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart"], dst, dur, progress, token)


WA_LIMIT = 16_000_000  # bytes


def act_whatsapp(src, dst, progress, token):
    """Fit under 16 MB by bitrate math (no two-pass): bitrate = budget / duration, retry smaller if over."""
    dur, codecs, h, _ = probe(src)
    if not codecs.get("video") or dur <= 0:
        raise RuntimeError("No video track / unknown duration")
    factor = 1.0
    for attempt in range(3):
        total_kbps = WA_LIMIT * 8 * 0.94 * factor / dur / 1000
        a_kbps = (0 if not codecs.get("audio") else 96 if total_kbps > 600 else 64 if total_kbps > 250 else 32)
        v_kbps = int(total_kbps - a_kbps)
        if v_kbps < 60:
            raise RuntimeError(f"Too long to fit 16 MB ({int(dur // 60)} min)")
        height = 720 if v_kbps >= 1400 else 540 if v_kbps >= 800 else 480 if v_kbps >= 450 else 360
        if has_nvenc():
            v = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-b:v", f"{v_kbps}k", "-maxrate", f"{v_kbps}k",
                 "-bufsize", f"{v_kbps * 2}k"]
        else:
            v = ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{v_kbps}k", "-maxrate", f"{v_kbps}k",
                 "-bufsize", f"{v_kbps * 2}k"]
        aargs = ["-c:a", "aac", "-b:a", f"{a_kbps}k", "-ac", "2"] if a_kbps else ["-an"]
        _ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?"] + _scale_h(height) + v + ["-pix_fmt", "yuv420p"] + aargs +
                ["-movflags", "+faststart"], dst, dur, progress, token)
        if os.path.getsize(dst) <= WA_LIMIT:
            return
        factor *= 0.85 * WA_LIMIT / os.path.getsize(dst)
    raise RuntimeError("Could not get under 16 MB")


# ---------- trim ----------
_T_SEC = re.compile(r"^\d{1,6}(\.\d{1,3})?$")
_T_CLK = re.compile(r"^(?:(\d{1,3}):)?(\d{1,2}):(\d{1,2}(?:\.\d{1,3})?)$")


def parse_time(text):
    """'90', '90.5', '1:30', '01:02:03.25' -> seconds (float). Raises BadInput."""
    s = (text or "").strip()
    if _T_SEC.match(s):
        return float(s)
    m = _T_CLK.match(s)
    if m:
        h, mi, se = int(m.group(1) or 0), int(m.group(2)), float(m.group(3))
        if mi >= 60 and m.group(1) is not None or se >= 60:
            raise BadInput("Invalid time")
        return h * 3600 + mi * 60 + se
    raise BadInput("Use seconds or mm:ss")


def fmt_time(sec):
    sec = max(0.0, float(sec))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}" if h >= 1 else f"{int(m)}:{s:05.2f}"


def trim_range(mode, a, b, dur):
    """-> (start, end) seconds after validation. mode: start (cut first a) / end (cut last a) / range (a..b)."""
    for x in (a, b):
        if not isinstance(x, (int, float)) or x != x or x < 0 or x > 10 ** 7:
            raise BadInput("Invalid time")
    if dur <= 0:
        raise BadInput("Unknown duration")
    if mode == "start":
        s, e = float(a), dur
    elif mode == "end":
        s, e = 0.0, dur - float(a)
    elif mode == "range":
        s, e = float(a), min(float(b), dur)
        if float(b) > dur + 0.05:
            raise BadInput(f"End is past the end ({fmt_time(dur)})")
    else:
        raise BadInput("Invalid trim mode")
    if s >= dur:
        raise BadInput(f"Start is past the end ({fmt_time(dur)})")
    if e - s < 0.05:
        raise BadInput("Nothing would be left")
    return s, e


TRIM_VIDEO_ENC = {"webm": VP9 + ["-c:a", "libopus", "-b:a", "128k"],
                  "wmv": ["-c:v", "wmv2", "-q:v", "3", "-c:a", "wmav2", "-b:a", "192k"]}


def act_trim(src, ext, opts, dst, progress, token):
    dur, codecs, _, _ = probe(src)
    s, e = trim_range(opts.get("mode"), opts.get("a", 0.0), opts.get("b", 0.0), dur)
    keep = e - s
    inargs = ["-ss", f"{s:.3f}"] if s > 0 else []
    if not opts.get("precise"):
        # Stream copy: near-instant, but video can only start on a keyframe (cut may snap earlier).
        outargs = ["-t", f"{keep:.3f}", "-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero", "-map_metadata", "0"]
        try:
            _ffmpeg(inargs, src, outargs, dst, keep, progress, token)
        except RuntimeError:
            token.check()  # e.g. a data stream the container can't take: keep just v/a/s
            outargs = ["-t", f"{keep:.3f}", "-map", "0:v?", "-map", "0:a?", "-map", "0:s?", "-c", "copy",
                       "-avoid_negative_ts", "make_zero", "-map_metadata", "0"]
            _ffmpeg(inargs, src, outargs, dst, keep, progress, token)
        if codecs.get("video") and s > 0:
            try:
                extra = probe(dst)[0] - keep
                if extra > 0.4:
                    token.note(f"Cut snapped to a keyframe (+{extra:.1f}s); use Precise for exact")
            except Exception:
                pass
        return
    # Precise: re-encode (frame accurate; -ss before -i with transcoding decodes and discards up to the cut).
    if ext in AUDIO or not codecs.get("video"):
        enc = AUDIO_ENC.get(ext, ["-c:a", "aac", "-b:a", "192k"])
        outargs = ["-t", f"{keep:.3f}", "-map", "0:a", "-vn"] + enc
    else:
        enc = TRIM_VIDEO_ENC.get(ext) or (_vcodec(20) + ["-c:a", "aac", "-b:a", "192k"])
        outargs = ["-t", f"{keep:.3f}", "-map", "0:v:0", "-map", "0:a?", "-map", "0:s?"] + enc + \
                  (["-c:s", "copy"] if codecs.get("subtitle") else []) + \
                  (["-movflags", "+faststart"] if ext in ("mp4", "mov", "m4v") else []) + \
                  ["-avoid_negative_ts", "make_zero", "-map_metadata", "0"]
    _ffmpeg(inargs, src, outargs, dst, keep, progress, token)


# ---------------- images ----------------
MAX_PIXELS = 120_000_000
_HEIF_LOCK = threading.Lock()
_heif_ready = False


def _pil():
    from PIL import Image
    Image.MAX_IMAGE_PIXELS = MAX_PIXELS  # Pillow raises DecompressionBombError above 2x this
    return Image


def _heif():
    global _heif_ready
    with _HEIF_LOCK:
        if not _heif_ready:
            import pillow_heif
            pillow_heif.register_heif_opener()
            _heif_ready = True


def conv_image(src, ext_in, ext_out, dst, progress, token):
    Image = _pil()
    if ext_in in ("heic", "heif"):
        _heif()
    try:
        with Image.open(src) as im:
            w, h = im.size
            if w * h > MAX_PIXELS:
                raise BadInput("Image too large")
            token.check()
            if ext_out == "gif" and getattr(im, "is_animated", False):
                im.save(dst, "GIF", save_all=True)
                return
            out = im
            if ext_out in ("jpg", "jpeg", "bmp", "pdf") and im.mode in ("RGBA", "LA", "P", "PA"):
                rgba = im.convert("RGBA")
                out = Image.new("RGB", im.size, (255, 255, 255))
                out.paste(rgba, mask=rgba.split()[-1])
            elif im.mode not in ("RGB", "RGBA", "L") and ext_out != "gif":
                out = im.convert("RGB")
            fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "gif": "GIF",
                   "pdf": "PDF", "ico": "ICO", "tiff": "TIFF"}[ext_out]
            kw = {"quality": 92} if fmt in ("JPEG", "WEBP") else {}
            if fmt == "PDF":
                kw["resolution"] = 150.0
            out.save(dst, fmt, **kw)
    except Image.DecompressionBombError:
        raise BadInput("Image too large")


# ---------------- pdf (pypdfium2: BSD-3/Apache-2.0) ----------------
PDF_DPI = 150
PDF_MAX_PAGES = 500
PDF_FOLDER_PAGES = 5   # a PDF with this many pages or more becomes a folder of pictures
PDF_MAX_PAGE_PIXELS = 40_000_000
_PDFIUM_LOCK = threading.Lock()  # PDFium is not thread-safe: one PDF job touches it at a time


def _open_pdf(src):
    import pypdfium2 as pdfium
    try:
        return pdfium.PdfDocument(src)
    except pdfium.PdfiumError as e:
        if getattr(e, "err_code", None) == 4:  # FPDF_ERR_PASSWORD
            raise RuntimeError("PDF is password protected")
        raise RuntimeError("Not a readable PDF")


def _page_text(page):
    tp = page.get_textpage()
    try:
        return tp.get_text_range().replace("\r\n", "\n").replace("\r", "\n")
    finally:
        tp.close()


def pdf_dpi(w_pt, h_pt, dpi=PDF_DPI, cap=PDF_MAX_PAGE_PIXELS):
    """Render resolution for a page of w x h points: PDF_DPI, lowered so the bitmap stays under `cap` pixels."""
    px = (w_pt / 72 * dpi) * (h_pt / 72 * dpi)
    if px > cap:
        dpi = max(10, int(dpi * (cap / px) ** 0.5))
    return dpi


def output_size(outs):
    """Total bytes of the files among the outputs (a folder result is counted through its pages)."""
    total = 0
    for p in outs:
        try:
            if os.path.isfile(p):
                total += os.path.getsize(p)
        except OSError:
            pass
    return total


def first_file(outs):
    """The first output that is a regular file (the result itself, or the first page inside a folder)."""
    return next((p for p in outs if os.path.isfile(p)), None)


def reserve_folder(parent, stem, created):
    """Atomically create a new folder `stem`, or `stem (1)`, `stem (2)`... if the name is taken. Never reuses one."""
    stem = stem[:150].rstrip(" .") or "output"
    for n in range(0, 10000):
        p = os.path.join(parent, stem if n == 0 else f"{stem} ({n})")
        if os.path.normcase(os.path.dirname(os.path.abspath(p))) != os.path.normcase(parent):
            raise BadInput("Output escapes the folder")
        try:
            os.mkdir(p)
        except FileExistsError:
            continue
        created.append(p)
        return p
    raise RuntimeError("Could not find a free folder name")


def conv_pdf(src, ext_out, dst, progress, token, created):
    """Returns the main result: `dst`, or the new folder when the PDF is long (PDF_FOLDER_PAGES or more pages
    as pictures), so that a long document does not scatter dozens of files next to it."""
    with _PDFIUM_LOCK:
        doc = _open_pdf(src)
        try:
            if ext_out == "txt":
                with open(dst, "w", encoding="utf-8") as f:
                    for i in range(len(doc)):
                        token.check()
                        page = doc[i]
                        try:
                            f.write(_page_text(page))
                        finally:
                            page.close()
                        f.write("\n")
                return dst
            n = min(len(doc), PDF_MAX_PAGES)
            folder, base = os.path.split(dst)
            stem = os.path.splitext(base)[0]
            main = dst
            into_folder = n >= PDF_FOLDER_PAGES
            if into_folder:
                os.remove(dst)             # the empty placeholder made by convert(); the pages go in a folder instead
                created.remove(dst)
                orig = os.path.splitext(os.path.basename(src))[0]
                main = reserve_folder(folder, orig, created)
                created.remove(main)
                created.insert(0, main)    # first entry = main result (Show in folder opens it)
                folder, stem = main, orig
            width = max(2, len(str(n)))
            for i in range(n):
                token.check()
                page = doc[i]
                try:
                    w, h = page.get_size()
                    dpi = pdf_dpi(w, h)
                    bm = page.render(scale=dpi / 72)
                    im = bm.to_pil()
                    if im.mode not in ("RGB", "L"):
                        im = im.convert("RGB")
                    if into_folder:
                        out = reserve_output(folder, f"{stem}_p{i + 1:0{width}d}", ext_out, created)
                    else:
                        out = dst if i == 0 else reserve_output(folder, f"{stem}_p{i + 1}", ext_out, created)
                    im.save(out, "JPEG" if ext_out == "jpg" else "PNG", **({"quality": 92} if ext_out == "jpg" else {}))
                    im = None
                    bm.close()
                finally:
                    page.close()
                progress((i + 1) / n)
            return main
        finally:
            doc.close()


def group_lines(lines):
    """[(top, bottom, text)] in reading order -> paragraphs. A vertical gap larger than ~0.9 line
    heights (or a jump upwards, e.g. a new column) starts a new paragraph."""
    paras, cur, prev = [], [], None
    for top, bottom, text in lines:
        if prev is not None:
            h = max(1.0, prev[0] - prev[1], top - bottom)
            gap = prev[1] - top  # PDF y grows upwards: previous bottom minus this top
            if gap > 0.9 * h or top > prev[0] + h:
                paras.append(cur)
                cur = []
        if text.strip():
            cur.append(text.strip())
        prev = (top, bottom)
    if cur:
        paras.append(cur)
    return [" ".join(" ".join(p).split()) for p in paras if p]


def _page_paragraphs(page):
    tp = page.get_textpage()
    try:
        lines = []
        for i in range(min(tp.count_rects(), 20000)):
            l, b, r, t = tp.get_rect(i)
            lines.append((t, b, tp.get_text_bounded(l, b, r, t)))
        return group_lines(lines)
    finally:
        tp.close()


def pdf_to_html(src, dst, token):
    """Text-only reflow of a PDF (paragraphs from line spacing, page breaks), HTML-escaped."""
    import html
    with _PDFIUM_LOCK:
        doc = _open_pdf(src)
        try:
            with open(dst, "w", encoding="utf-8") as f:
                f.write("<html><body>")
                for i in range(len(doc)):
                    token.check()
                    if i:
                        f.write('<hr/>')
                    page = doc[i]
                    try:
                        paras = _page_paragraphs(page)
                    finally:
                        page.close()
                    for para in paras:
                        f.write("<p>" + html.escape(para) + "</p>")
                f.write("</body></html>")
        finally:
            doc.close()


# ---------------- pandoc ----------------
def conv_pandoc(src, ext_in, ext_out, dst, token):
    exe = pandoc()
    if not exe:
        raise RuntimeError("pandoc not installed")
    cmd = [exe, "--sandbox", "-f", PANDOC_IN[ext_in], "-o", dst]
    if ext_out == "pdf":
        cmd.append("--pdf-engine=" + pdf_engine())
    else:
        cmd += ["-t", PANDOC_OUT[ext_out]]
    if ext_out in ("html", "rtf"):
        cmd.append("--standalone")
    cmd += ["--", src]
    rc, err = _run(cmd, token, timeout=600)
    if rc != 0:
        raise RuntimeError(err[-120:] or "pandoc failed")


# ---------------- Office via COM ----------------
GetWindowThreadProcessId = user32.GetWindowThreadProcessId


def _pid_of_hwnd(hwnd):
    pid = wintypes.DWORD()
    if hwnd:
        GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    return pid.value or None


OFFICE_TIMEOUT = 180  # seconds per Office conversion
class _PE32(ctypes.Structure):
    _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wintypes.DWORD),
                ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]


kernel32.CreateToolhelp32Snapshot.restype = ctypes.c_void_p


def _pids_named(exe):
    out = set()
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snap in (0, -1, ctypes.c_void_p(-1).value):
        return out
    try:
        e = _PE32()
        e.dwSize = ctypes.sizeof(_PE32)
        ok = kernel32.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == exe.lower():
                out.add(e.th32ProcessID)
            ok = kernel32.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(e))
    finally:
        kernel32.CloseHandle(ctypes.c_void_p(snap))
    return out


NOPASS = "recaster-no-password"  # makes protected files fail instead of showing a password prompt


_OFFICE_TMP = re.compile(r"^(mso[0-9A-F]{1,8}\.tmp|~\$.*|~WR[A-Z]\d+\.tmp|[0-9A-F]{8}\.tmp)$", re.I)


def _office_temps(folder):
    try:
        return {e.name for e in os.scandir(folder) if _OFFICE_TMP.match(e.name)}
    except OSError:
        return set()


def _office_session(kind, work, token, folder=None):
    """Start a private Office instance, run work(app), quit it and make sure that exact process is gone.
    Cancel (token) terminates only this instance's PID. If we had to kill it, Office temp files that
    appeared in the output folder during this job are removed (never pre-existing ones)."""
    import pythoncom
    pythoncom.CoInitialize()
    holder = []
    temps_before = _office_temps(folder) if folder else set()
    try:
        _office_inner(kind, work, token, holder)
    finally:
        import gc
        gc.collect()
        pythoncom.CoUninitialize()
        for pid in holder:
            if pid < 0:
                continue
            if not _wait_pid(pid, 8000):
                log.error("office %s did not exit, terminating our instance", kind)
                _kill_pid(pid)
            token.drop_pid(pid)
        if folder and (token.cancelled or -1 in holder):
            for name in _office_temps(folder) - temps_before:
                try:
                    os.remove(os.path.join(folder, name))
                except OSError:
                    pass


def _office_inner(kind, work, token, holder):
    import win32com.client as wc
    app = dog = None
    shared = False
    before = _pids_named("POWERPNT.EXE") if kind == "ppt" else set()
    try:
        app = wc.DispatchEx({"word": "Word.Application", "excel": "Excel.Application",
                             "ppt": "PowerPoint.Application"}[kind])
        if kind == "word":
            cap = "Recaster-" + uuid.uuid4().hex
            app.Caption = cap
            pid = _pid_of_hwnd(user32.FindWindowW("OpusApp", cap))
        elif kind == "excel":
            pid = _pid_of_hwnd(app.Hwnd)
        else:
            # PowerPoint is single-instance: our PID is the POWERPNT.EXE that didn't exist before.
            new = _pids_named("POWERPNT.EXE") - before
            pid = new.pop() if len(new) == 1 else None
            if pid is None:
                shared = True  # the user's own PowerPoint: never Quit or kill it
                log.debug("ppt: attached to an existing PowerPoint; it will be left running")
        if pid:
            holder.append(pid)
            token.add_pid(pid)
            # Watchdog: a hidden modal dialog would otherwise hang the job forever. Kills only our instance.
            dog = threading.Timer(OFFICE_TIMEOUT, lambda: (holder.append(-1), _kill_pid(pid)))
            dog.daemon = True
            dog.start()
        else:
            log.error("office %s: could not determine our instance's PID", kind)
        app.AutomationSecurity = 3  # msoAutomationSecurityForceDisable: no macros
        token.check()
        try:
            work(app)
        except Exception:
            token.check()
            if -1 in holder:
                raise RuntimeError("Office did not respond (timed out)")
            raise
    finally:
        if dog is not None:
            dog.cancel()
        if app is not None:
            if not shared:
                try:
                    app.Quit()
                except Exception:
                    pass
            app = None


def conv_word(src, ext_out, dst, token):
    def work(app):
        app.Visible = False
        app.DisplayAlerts = 0
        opts = app.Options
        old_links = opts.UpdateLinksAtOpen
        opts.UpdateLinksAtOpen = False
        doc = None
        try:
            doc = app.Documents.Open(FileName=src, ConfirmConversions=False, ReadOnly=True, AddToRecentFiles=False,
                                     PasswordDocument=NOPASS, Revert=False, Visible=False, NoEncodingDialog=True)
            token.check()
            doc.SaveAs2(FileName=dst, FileFormat=WORD_SAVE[ext_out], AddToRecentFiles=False)
        finally:
            if doc is not None:
                try:
                    doc.Close(0)
                except Exception:
                    pass
            try:
                opts.UpdateLinksAtOpen = old_links  # it's a persistent user setting: restore it
            except Exception:
                pass
    _office_session("word", work, token, os.path.dirname(dst))


def conv_ppt(src, dst, token):
    def work(app):
        app.DisplayAlerts = 1  # ppAlertsNone
        p = None
        try:
            p = app.Presentations.Open(src, True, False, False)  # ReadOnly, Untitled, WithWindow
            token.check()
            p.SaveAs(dst, 32)  # ppSaveAsPDF
        finally:
            if p is not None:
                try:
                    p.Close()
                except Exception:
                    pass
    _office_session("ppt", work, token, os.path.dirname(dst))


def conv_excel(src, ext_out, dst, token):
    def work(app):
        app.Visible = False
        app.DisplayAlerts = False
        app.EnableEvents = False
        app.AskToUpdateLinks = False
        wb = None
        try:
            wb = app.Workbooks.Open(src, UpdateLinks=0, ReadOnly=True, Password=NOPASS, IgnoreReadOnlyRecommended=True,
                                    Notify=False, AddToMru=False, Editable=False)
            token.check()
            if ext_out == "pdf":
                wb.ExportAsFixedFormat(0, dst)
            else:
                wb.SaveAs(dst, {"xlsx": 51, "csv": 6}[ext_out])
        finally:
            if wb is not None:
                try:
                    wb.Close(False)
                except Exception:
                    pass
    _office_session("excel", work, token, os.path.dirname(dst))


# ---------------- dispatcher ----------------
def output_name(stem, target):
    if target == "a:audio":
        return stem, "mp3"
    suffix = {"a:compress": " (compressed)", "a:wa": " (WhatsApp)", "a:1080": " (1080p)", "a:720": " (720p)",
              "a:480": " (480p)", "a:trim": " (trimmed)"}.get(target)
    return (stem + suffix, None) if suffix else (stem, target)


def convert(src, target, progress=lambda f: None, token=None, opts=None):
    """Convert src next to the original. Returns the list of created files (first = main result).
    On any failure or cancel, everything created is deleted."""
    token = token or CancelToken()
    opts = opts or {}
    src = validate_source(src)
    ext_in = os.path.splitext(src)[1].lower().lstrip(".")
    if not is_allowed(ext_in, target):
        raise BadInput("Format not allowed")
    folder, name = os.path.split(src)
    stem, ext_out = output_name(os.path.splitext(name)[0], target)
    if ext_out is None:  # actions keep a sensible container
        ext_out = ext_in if target == "a:trim" else "mp4"
    created = []
    tmpdir = None
    main = None
    try:
        token.check()
        dst = reserve_output(folder, stem, ext_out, created)
        log.debug("convert %s -> %s (%s)", short(src), target, short(dst))
        if target == "a:trim":
            act_trim(src, ext_in, opts, dst, progress, token)
        elif target == "a:audio":
            conv_media(src, ext_in, "mp3", dst, progress, token)
        elif target == "a:compress":
            act_compress(src, int(opts.get("crf", 28)), dst, progress, token)
        elif target == "a:wa":
            act_whatsapp(src, dst, progress, token)
        elif target in ("a:1080", "a:720", "a:480"):
            act_resize(src, int(target[2:]), dst, progress, token)
        elif ext_in == "pdf":
            if ext_out == "docx":
                # Word's PDF import shows an unsuppressible dialog, so: text via pypdfium2 -> HTML -> pandoc -> docx
                tmpdir = tempfile.mkdtemp(prefix="hc-")
                mid = os.path.join(tmpdir, "doc.html")
                pdf_to_html(src, mid, token)
                conv_pandoc(mid, "html", "docx", dst, token)
            else:
                main = conv_pdf(src, ext_out, dst, progress, token, created)
        elif ext_in in DOC_PPT:
            conv_ppt(src, dst, token)
        elif ext_in in DOC_XLS:
            conv_excel(src, ext_out, dst, token)
        elif _uses_word(ext_in, ext_out) and ext_in in DOC_WORD | {"txt"}:
            conv_word(src, ext_out, dst, token)
        elif ext_in in PANDOC_IN:
            if ext_out == "pdf" and not pdf_engine():
                # pandoc -> temporary docx (private temp dir) -> Word -> pdf
                tmpdir = tempfile.mkdtemp(prefix="hc-")
                mid = os.path.join(tmpdir, "doc.docx")
                conv_pandoc(src, ext_in, "docx", mid, token)
                conv_word(mid, "pdf", dst, token)
            else:
                conv_pandoc(src, ext_in, ext_out, dst, token)
        elif ext_in in VIDEO | AUDIO or ext_in == "gif" and ext_out in ("png", "webp", "mp4", "webm", "mkv", "mov"):
            conv_media(src, ext_in, ext_out, dst, progress, token)
        elif ext_in in IMAGE:
            conv_image(src, ext_in, ext_out, dst, progress, token)
        else:
            raise BadInput(f"Can't convert .{ext_in}")
        token.check()
        main = main or dst
        if os.path.isdir(main):
            if not any(os.path.getsize(p) > 0 for p in created if os.path.isfile(p)):
                raise RuntimeError("Conversion produced no output")
        elif not os.path.exists(main) or os.path.getsize(main) == 0:
            raise RuntimeError("Conversion produced no output")
    except BaseException:
        for p in reversed(created):  # files first, then the folder that held them
            if os.path.isdir(p):
                try:
                    os.rmdir(p)      # only if empty: never delete something the user put there
                except OSError:
                    pass
                continue
            for _ in range(10):  # a just-killed process may hold the handle for a moment
                try:
                    os.remove(p)
                    break
                except FileNotFoundError:
                    break
                except OSError:
                    time.sleep(0.2)
        raise
    finally:
        if tmpdir:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)
    progress(1.0)
    return created


# ---------------- optional: move the original to the Recycle Bin after a successful conversion ----------------
class _SHFILEOPSTRUCT(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", wintypes.LPCWSTR),
                ("pTo", wintypes.LPCWSTR), ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(path):
    """Move one file to the Recycle Bin (FOF_ALLOWUNDO: restorable). Returns True on success."""
    op = _SHFILEOPSTRUCT()
    op.wFunc = 3                                   # FO_DELETE
    op.pFrom = os.path.abspath(path) + "\0"        # double-NUL terminated list
    op.fFlags = 0x0040 | 0x0010 | 0x0004 | 0x0400  # ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI
    return ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) == 0 and not op.fAnyOperationsAborted


def recycle_original(src, out):
    """Recycle `src` only if `out` is a real, non-empty, different file. Never raises."""
    try:
        if not (os.path.isfile(out) and os.path.getsize(out) > 0 and os.path.isfile(src)):
            return False
        if os.path.normcase(os.path.abspath(src)) == os.path.normcase(os.path.abspath(out)):
            return False
        return recycle(src)
    except Exception:
        log.error("could not recycle original", exc_info=True)
        return False
