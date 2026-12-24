"""Shared helpers: app-data paths, logging, safe executable lookup, atomic JSON, launch commands.

Kept import-light (stdlib only) so the `--convert` client path starts fast.
"""
import os, sys, json, ctypes, logging, tempfile, threading

APP = "Recaster"
VERSION = "1.1.2"
COPYRIGHT = "Copyright (c) 2026 Recaster contributors"
LICENSE_NAME = "MIT"
# The project's GitHub page. "Check for updates" only OPENS this in the browser; the app itself connects only
# for the optional daily check in updates.py. Change it in one place here (and in installer\Recaster.iss) when you fork.
REPO_URL = "https://github.com/Aditya-Sh9/Recaster"
RELEASES_URL = REPO_URL + "/releases"
SITE_URL = "https://getrecaster.vercel.app"
DEBUG = os.environ.get("RECASTER_DEBUG") == "1"
FROZEN = bool(getattr(sys, "frozen", False))
APPDIR = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"), APP)
LOG_PATH = os.path.join(APPDIR, "hc.log")
STATE_PATH = os.path.join(APPDIR, "state.json")

log = logging.getLogger("hc")


def code_dir():
    """Folder holding our code / exe (never the current working directory)."""
    if FROZEN:
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def root_dir():
    """Project folder: next to the exe when frozen; the parent of src/ when running from source."""
    return code_dir() if FROZEN else os.path.dirname(code_dir())


def harden_process():
    """Remove the CWD from DLL search and move the CWD away from wherever we were launched
    (Explorer launches context-menu verbs with the file's folder as CWD)."""
    try:
        ctypes.windll.kernel32.SetDllDirectoryW("")
    except Exception:
        pass
    try:
        os.makedirs(APPDIR, exist_ok=True)
        os.chdir(APPDIR)
    except OSError:
        pass


def setup_logging():
    """Errors only (size-capped rotating file), or everything when RECASTER_DEBUG=1.
    The file is opened lazily (delay=True), so an error-free run never touches the disk."""
    from logging.handlers import RotatingFileHandler
    os.makedirs(APPDIR, exist_ok=True)
    h = RotatingFileHandler(LOG_PATH, maxBytes=256 * 1024, backupCount=1, encoding="utf-8", delay=True)
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname).1s %(threadName)s %(message)s"))
    root = logging.getLogger()
    root.handlers[:] = [h]
    root.setLevel(logging.ERROR)  # third-party libraries (comtypes is very chatty): errors only, always
    log.setLevel(logging.DEBUG if DEBUG else logging.ERROR)  # our "hc.*" loggers
    # Never let an exception in a stray thread vanish silently or kill anything.
    def _thread_hook(a):
        log.error("unhandled in thread %s: %s", getattr(a.thread, "name", "?"), a.exc_type.__name__,
                  exc_info=(a.exc_type, a.exc_value, a.exc_traceback))
    threading.excepthook = _thread_hook


def short(path):
    """What we put in logs: full path only in debug mode, else just the extension."""
    if DEBUG:
        return path
    return "*" + os.path.splitext(path or "")[1].lower()


# ---------- executables (never resolved from the CWD) ----------
_EXE_CACHE = {}
_LAD = os.environ.get("LOCALAPPDATA", "")
_PF = os.environ.get("ProgramFiles", r"C:\Program Files")
EXTRA_LOCATIONS = {
    "pandoc": [os.path.join(_LAD, "Pandoc", "pandoc.exe"), os.path.join(_PF, "Pandoc", "pandoc.exe"),
               os.path.join(_LAD, "Microsoft", "WinGet", "Links", "pandoc.exe")],
}


def find_exe(name, refresh=False):
    """Absolute path of name.exe: our own folder first (bundled tools: <app>\\bin\\ffmpeg.exe),
    then absolute PATH entries, then known install dirs. Unlike shutil.which on Windows, the CWD
    is never searched."""
    if not refresh and name in _EXE_CACHE:
        return _EXE_CACHE[name]
    fn = name + ".exe"
    cands = [os.path.join(code_dir(), fn), os.path.join(code_dir(), "bin", fn), os.path.join(root_dir(), "bin", fn)]
    for d in os.environ.get("PATH", "").split(os.pathsep):
        d = d.strip().strip('"')
        if d and os.path.isabs(d):
            cands.append(os.path.join(d, fn))
    cands += EXTRA_LOCATIONS.get(name, [])
    hit = None
    for c in cands:
        try:
            if os.path.isfile(c):
                hit = os.path.abspath(c)
                break
        except OSError:
            pass
    _EXE_CACHE[name] = hit
    return hit


def system_exe(name):
    """Absolute path of a Windows binary (explorer.exe lives in %WINDIR%)."""
    win = os.environ.get("WINDIR", r"C:\Windows")
    p = os.path.join(win, name)
    return p if os.path.isfile(p) else os.path.join(win, "System32", name)


# ---------- launching ourselves ----------
def launcher():
    """argv prefix that starts this app without a console: [exe] when frozen, [pythonw, app.py] otherwise."""
    if FROZEN:
        return [os.path.abspath(sys.executable)]
    pyw = os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "pythonw.exe")
    if not os.path.isfile(pyw):
        pyw = os.path.abspath(sys.executable)
    return [pyw, os.path.join(code_dir(), "app.py")]


def quote_arg(a):
    """Quote for a Windows command line. Paths can't contain '"', and we reject any arg that does."""
    if '"' in a or "\x00" in a:
        raise ValueError("bad character in argument")
    return f'"{a}"'


def command_line(extra):
    """Registry-ready command string, e.g. '"C:\\..\\Recaster.exe" --convert "%1" png'."""
    parts = [quote_arg(p) for p in launcher()]
    for a in extra:
        parts.append(a if a == '"%1"' else (a if a.replace("-", "").replace(":", "").isalnum() else quote_arg(a)))
    return " ".join(parts)


# ---------- autostart (HKCU Run value only) ----------
RUNKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUNVALUE = APP


def autostart_value():
    """The current HKCU Run command for us, or None."""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUNKEY) as k:
            v = winreg.QueryValueEx(k, RUNVALUE)[0]
            return v if isinstance(v, str) else None
    except OSError:
        return None


def set_autostart(on):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUNKEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, RUNVALUE, 0, winreg.REG_SZ, command_line([]))
        else:
            try:
                winreg.DeleteValue(k, RUNVALUE)
            except OSError:
                pass


def migrate_legacy():
    """One-time carry-over from the old name (HoverConvert): copy settings, move autostart and the right-click menu.
    Runs once (marker file); never raises."""
    import shutil, winreg
    marker = os.path.join(APPDIR, ".migrated-from-hoverconvert")
    try:
        if os.path.exists(marker):
            return
        os.makedirs(APPDIR, exist_ok=True)
        old = os.path.join(os.path.dirname(APPDIR), "HoverConvert")
        if os.path.isdir(old):
            for n in ("settings.json", "prefs.json", "state.json"):
                s, d = os.path.join(old, n), os.path.join(APPDIR, n)
                if os.path.isfile(s) and not os.path.exists(d):
                    shutil.copy2(s, d)
        was_auto = False
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUNKEY, 0, winreg.KEY_SET_VALUE) as k:
                winreg.DeleteValue(k, "HoverConvert")
                was_auto = True
        except OSError:
            pass
        if was_auto and autostart_value() is None:
            set_autostart(True)
        import shellmenu
        if shellmenu.remove_legacy() and not shellmenu.installed():
            shellmenu.install()
        open(marker, "w").close()
    except Exception:
        log.error("legacy migration failed", exc_info=True)


def command_target(cmd):
    """First (quoted) token of a command string: the executable it starts."""
    cmd = (cmd or "").strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        return cmd[1:end] if end > 0 else cmd[1:]
    return cmd.split(" ", 1)[0]


def repair_autostart():
    """If 'Start with Windows' is on but points at an exe that no longer exists (the portable folder
    was moved/renamed), point it at us. Never turns autostart on by itself. Returns True if rewritten."""
    v = autostart_value()
    if v is None or v == command_line([]):
        return False
    if os.path.isfile(command_target(v)):
        # another valid copy (e.g. the installed app vs. a source checkout): leave it alone ...
        script = [t.strip('"') for t in v.split(' "')[1:] if t.strip('"').lower().endswith("app.py")]
        if not script or os.path.isfile(script[0]):
            return False
        # ... unless it is a source checkout whose app.py has moved (e.g. into src\)
    set_autostart(True)
    return True


# ---------- first-run state / docs / links ----------
def read_state():
    return read_json(STATE_PATH, {})


def write_state(**kv):
    s = read_state()
    s.update(kv)
    try:
        atomic_write_json(STATE_PATH, s)
    except OSError:
        log.error("could not save state", exc_info=True)


def is_portable():
    """A frozen copy that wasn't installed by the setup program (no 'installed.txt' marker beside the exe)."""
    return FROZEN and not os.path.isfile(os.path.join(code_dir(), "installed.txt"))


DOCS = {"friendly": "Recaster-Friendly-Guide", "technical": "Recaster-Technical-Guide"}


def doc_path(which, ext="pdf"):
    name = DOCS[which] + "." + ext
    for d in (os.path.join(root_dir(), "docs"), os.path.join(root_dir(), "docs", "html")):
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def open_doc(which):
    """Open a bundled guide offline: the PDF in the default viewer, else the HTML copy in the browser."""
    for ext in ("pdf", "html"):
        p = doc_path(which, ext)
        if p:
            try:
                os.startfile(p)  # noqa: S606 - local file we ship, opened with its registered app
                return True
            except OSError:
                continue  # no PDF viewer registered: try the HTML copy
    return False


def open_url(url):
    """Hand a fixed https URL to the default browser. This makes no connection itself."""
    if not url.startswith("https://"):
        return False
    import webbrowser
    return webbrowser.open(url)


# ---------- JSON store ----------
def read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def atomic_write_json(path, data):
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, separators=(",", ":"))
        os.replace(tmp, path)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
