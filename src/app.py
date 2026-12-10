"""Recaster: hold Shift over a file in Explorer/Desktop -> pick a format -> converted locally.

Entry points:
  app.py                         tray app (single instance)
  app.py --convert "<file>" fmt  right-click verb: hand the job to the running instance (or become it)
  app.py --trim "<file>"         right-click "Trim...": open the trim panel in the running instance
  app.py --welcome               start (or, if already running, keep running) and show the Welcome window
  app.py --quit                  ask the running instance to quit and wait for it (used by Setup)
  app.py --cleanup               remove this copy's right-click verbs and Run value (used by the uninstaller)
"""
import os, sys, time, ctypes, logging, subprocess, threading
from ctypes import wintypes

import common
from common import log, short

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32 = ctypes.windll.user32
MUTEX_NAME = "RecasterSingleton"
_mutex = None


def acquire_mutex():
    global _mutex
    h = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    err = ctypes.get_last_error()
    if not h:
        return False
    if err == 183:  # ERROR_ALREADY_EXISTS
        kernel32.CloseHandle(h)
        return False
    _mutex = h
    return True


# ---------------- message validation (IPC input is untrusted) ----------------
MAX_BATCH = 1000


def valid_msg(msg):
    """Strict schema check. Returns the normalized message or None."""
    import engine
    if not isinstance(msg, dict) or not isinstance(msg.get("cmd"), str):
        return None
    cmd = msg["cmd"]
    if cmd in ("ping", "welcome", "quit"):
        return {"cmd": cmd} if set(msg) == {"cmd"} else None
    if cmd == "convert" and set(msg) == {"cmd", "path", "target"} or cmd == "trim" and set(msg) == {"cmd", "path"}:
        path = msg["path"]
        if not isinstance(path, str):
            return None
        try:
            path = engine.validate_source(path)
        except engine.BadInput:
            return None
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        if cmd == "trim":
            return {"cmd": "trim", "path": path} if "a:trim" in engine.actions_for(ext) else None
        t = msg["target"]
        if not isinstance(t, str) or (t.startswith("a:") and t not in engine.MENU_ACTIONS) or not engine.is_allowed(ext, t):
            return None
        return {"cmd": "convert", "path": path, "target": t}
    return None


def client(args):
    """Explorer runs us once per selected file: pass the job to the primary instance (start it if needed)."""
    import ipc
    if args[0] == "--convert" and len(args) == 3:
        msg = {"cmd": "convert", "path": args[1], "target": args[2]}
    elif args[0] == "--trim" and len(args) == 2:
        msg = {"cmd": "trim", "path": args[1]}
    else:
        return 2
    msg = valid_msg(msg)
    if not msg:
        log.error("rejected command-line job")
        return 2
    deadline = time.monotonic() + 20
    while True:
        if ipc.send(msg):
            return 0
        if acquire_mutex():
            from tray import App
            return App(initial=[msg]).run()
        if time.monotonic() > deadline:
            log.error("could not reach the running instance")
            return 1
        time.sleep(0.15)


def quit_running(timeout=15):
    """Installer/uninstaller helper: ask the running instance to quit (it cancels its jobs and removes
    partial outputs), then wait until it has released the single-instance mutex."""
    import ipc
    if acquire_mutex():
        return 0  # nothing was running
    ipc.send({"cmd": "quit"})
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if acquire_mutex():
            return 0
        time.sleep(0.2)
    return 1


def cleanup():
    """Uninstaller helper: remove the right-click verbs and the Run value if they point at THIS copy."""
    import shellmenu
    rc = 0
    try:
        if shellmenu.installed() and shellmenu.up_to_date():
            shellmenu.uninstall()
    except OSError:
        rc = 1
    v = common.autostart_value()
    if v is not None:
        me = os.path.normcase(os.path.abspath(common.launcher()[0]))
        if os.path.normcase(os.path.abspath(common.command_target(v))) == me:
            try:
                common.set_autostart(False)
            except OSError:
                rc = 1
    return rc


def main():
    common.harden_process()
    common.setup_logging()
    args = sys.argv[1:]
    if args[:1] not in (["--quit"], ["--cleanup"]):
        common.migrate_legacy()
    if args[:1] == ["--wait-pid"] and len(args) >= 2 and args[1].isdigit():
        h = kernel32.OpenProcess(0x00100000, False, int(args[1]))  # SYNCHRONIZE
        if h:
            kernel32.WaitForSingleObject(h, 15000)
            kernel32.CloseHandle(h)
        args = args[2:]
    try:
        if args[:1] in (["--convert"], ["--trim"]):
            return client(args)
        if args == ["--quit"]:
            return quit_running()
        if args == ["--cleanup"]:
            return cleanup()
        welcome = args[:1] == ["--welcome"]
        if not acquire_mutex():
            # Already running (e.g. the Start-menu shortcut was clicked again): show the Welcome/help
            # window so the click visibly does something. Autostart at sign-in never hits this path.
            import ipc
            ipc.send({"cmd": "welcome"})
            return 0
        from tray import App
        return App(welcome=welcome).run()
    except Exception:
        log.error("fatal", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
