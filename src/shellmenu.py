"""Classic right-click "Convert to..." cascading menu, written ONLY under HKCU\\Software\\Classes.

Layout per extension (SystemFileAssociations applies regardless of which app owns the type):
  HKCU\\Software\\Classes\\SystemFileAssociations\\.mp4\\shell\\Recaster
      MUIVerb="Convert to...", SubCommands="", Icon, MultiSelectModel=Player
      shell\\01png  (default)="PNG"   command (default)="<exe>" --convert "%1" png
Explorer runs the command once per selected file; the running app gathers those into one batch.
"""
import os, ctypes, winreg, logging

import engine
from common import command_line, launcher

log = logging.getLogger("hc.shell")
BASE = r"Software\Classes\SystemFileAssociations"
VERB = "Recaster"


def _exts():
    exts = set(engine._BASE) | set(engine.PANDOC_IN)
    return sorted(e for e in exts if engine.targets_for(e) or engine.actions_for(e))


def _delete_tree(root, path):
    try:
        with winreg.OpenKey(root, path, 0, winreg.KEY_ALL_ACCESS) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                except OSError:
                    break
                _delete_tree(root, path + "\\" + sub)
        winreg.DeleteKey(root, path)
    except FileNotFoundError:
        pass


def _set(key, name, value):
    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)


def _notify():
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    except Exception:
        pass


def install():
    icon = launcher()[0]
    n = 0
    for ext in _exts():
        root = f"{BASE}\\.{ext}\\shell\\{VERB}"
        _delete_tree(winreg.HKEY_CURRENT_USER, root)
        items = engine.targets_for(ext) + [a for a in engine.actions_for(ext) if a not in engine.MENU_EXCLUDED]
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, root) as k:
            _set(k, "MUIVerb", "Convert to…")
            _set(k, "SubCommands", "")
            _set(k, "MultiSelectModel", "Player")
            _set(k, "Icon", icon)
        for i, t in enumerate(items):
            sub = f"{root}\\shell\\{i:02d}{t.replace(':', '_')}"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub) as k:
                _set(k, "MUIVerb", engine.label(t) if t.startswith("a:") else t.upper())
                _set(k, "MultiSelectModel", "Player")
                if i == len(engine.targets_for(ext)) and t.startswith("a:"):
                    winreg.SetValueEx(k, "CommandFlags", 0, winreg.REG_DWORD, 0x20)  # ECF_SEPARATORBEFORE
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub + "\\command") as k:
                _set(k, "", command_line(["--convert", '"%1"', t]))
        if "a:trim" in engine.actions_for(ext):
            sub = f"{root}\\shell\\99trim"
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub) as k:
                _set(k, "MUIVerb", "Trim…")
                winreg.SetValueEx(k, "CommandFlags", 0, winreg.REG_DWORD, 0x20)
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, sub + "\\command") as k:
                _set(k, "", command_line(["--trim", '"%1"']))
        n += 1
    _notify()
    log.debug("right-click menu installed for %d extensions", n)
    return n


def uninstall():
    n = 0
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, BASE) as k:
            exts = []
            i = 0
            while True:
                try:
                    exts.append(winreg.EnumKey(k, i))
                except OSError:
                    break
                i += 1
    except FileNotFoundError:
        exts = []
    for e in exts:
        p = f"{BASE}\\{e}\\shell\\{VERB}"
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, p).Close()
        except FileNotFoundError:
            continue
        _delete_tree(winreg.HKEY_CURRENT_USER, p)
        n += 1
        for leftover in (f"{BASE}\\{e}\\shell", f"{BASE}\\{e}"):  # remove parents only if totally empty
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, leftover) as k:
                    subkeys, values, _ = winreg.QueryInfoKey(k)
                if subkeys or values:
                    break
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, leftover)
            except OSError:
                break
    _notify()
    return n


def remove_legacy(old_verb="HoverConvert"):
    """One-time cleanup after the HoverConvert -> Recaster rename: delete the old right-click verbs. Returns how many."""
    n = 0
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, BASE) as k:
            exts = [winreg.EnumKey(k, i) for i in range(winreg.QueryInfoKey(k)[0])]
    except OSError:
        return 0
    for e in exts:
        p = f"{BASE}\{e}\shell\{old_verb}"
        try:
            winreg.OpenKey(winreg.HKEY_CURRENT_USER, p).Close()
        except OSError:
            continue
        _delete_tree(winreg.HKEY_CURRENT_USER, p)
        n += 1
    if n:
        _notify()
    return n


def installed():
    try:
        winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\.png\\shell\\{VERB}").Close()
        return True
    except OSError:
        return False


def up_to_date():
    """True if the installed commands point at the current launcher (exe vs. pythonw+script)."""
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, f"{BASE}\\.png\\shell\\{VERB}\\shell\\00jpg\\command") as k:
            return winreg.QueryValueEx(k, "")[0] == command_line(["--convert", '"%1"', "jpg"])
    except OSError:
        return False
