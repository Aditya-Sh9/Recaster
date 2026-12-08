"""Shift+1..9 quick-pick for the hover popup.

The keys are registered with RegisterHotKey ONLY while the popup is waiting for a pick, and released the moment it
leaves that state. RegisterHotKey makes Windows deliver the combination to us and not to Explorer (so Explorer's
type-to-select never sees it). No keyboard hook, no key logging: we only ever see the 1-9 combinations we registered.
"""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter

log = logging.getLogger("hc.hotkeys")
user32 = ctypes.windll.user32
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
MOD_SHIFT, MOD_NOREPEAT, WM_HOTKEY = 0x0004, 0x4000, 0x0312
BASE_ID = 0x4C40


class HotKeys(QAbstractNativeEventFilter):
    def __init__(self, on_pick):
        super().__init__()
        self.on_pick = on_pick      # called with a 0-based index on the GUI thread
        self.ids = []

    def set(self, count):
        """Register Shift+1..Shift+count (max 9). Safe to call repeatedly."""
        self.clear()
        for i in range(max(0, min(int(count), 9))):
            if user32.RegisterHotKey(None, BASE_ID + i, MOD_SHIFT | MOD_NOREPEAT, 0x31 + i):
                self.ids.append(BASE_ID + i)
            else:
                log.debug("hotkey Shift+%d unavailable (taken by another app)", i + 1)

    def clear(self):
        while self.ids:
            user32.UnregisterHotKey(None, self.ids.pop())

    def nativeEventFilter(self, event_type, message):
        try:
            if event_type == b"windows_generic_MSG":
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY and BASE_ID <= msg.wParam < BASE_ID + 9 and msg.wParam in self.ids:
                    self.on_pick(msg.wParam - BASE_ID)
                    return True, 0
        except Exception:
            log.error("hotkey filter failed", exc_info=True)
        return False, 0
