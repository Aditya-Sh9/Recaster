"""Recaster UI widgets: hover popup, trim panel, settings dialog, tray icon art, image thumbnails.

Widgets are created once and reused; the popup's buttons come from a pool that only grows (to the largest
count ever needed, 9), so showing the popup never allocates or deletes widgets.
"""
import os, threading, logging
from collections import OrderedDict

from PySide6.QtCore import (Qt, QTimer, QPoint, QPointF, QSize, Signal, QObject, QPropertyAnimation, QEasingCurve, QParallelAnimationGroup, QRectF)
from PySide6.QtGui import QPainter, QColor, QFont, QPixmap, QPainterPath, QImage, QIcon, QKeySequence, QShortcut, QPen
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout, QGridLayout, QLabel, QPushButton,
                               QGraphicsOpacityEffect, QProgressBar, QLineEdit, QCheckBox, QButtonGroup, QMenu,
                               QDialog, QFormLayout, QComboBox, QSpinBox, QDialogButtonBox, QFrame)

import engine

log = logging.getLogger("hc.ui")

ACCENT = "#1c1c20"        # brand graphite (tray icon); the popup uses THEME tokens
ACCENT_HI = "#f2f2f4"
TEXT = "#f2f2f7"          # dark-theme text (welcome/settings still use these)
MUTED = "#9d9db2"
CAT_COLORS = {"image": "#2dd4bf", "video": "#7cb8f7", "audio": "#fbbf24", "pdf": "#f87171", "data": "#4ade80",
              "doc": "#60a5fa", "action": "#e4e4e7"}   # kept for the welcome window; the popup itself is neutral
SHADOW = 14               # transparent margin around frameless panels (drawn soft shadow lives here)
UI_FONT, MONO_FONT = "Segoe UI", "Consolas"

# The popup follows the Windows app theme (light/dark). Indigo stays the only accent in both.
THEMES = {
    "dark": dict(
        surface=(20, 20, 28, 250), edge=(255, 255, 255, 30), shadow=1.0, tile_fill=(255, 255, 255, 15),
        tile_edge=(255, 255, 255, 26), tile_fg="#d6d6ea", icon="#c9c9d9", key="#7c7c94", accent_text="#4fc29b", go="#4fc29b", on_go="#0c1b15", stop="#ff8a8d", stop_tile="#3a1c20", stop_fill="rgba(255,107,111,0.12)", stop_edge="rgba(255,107,111,0.45)", acc="#f2f2f4", acc_hi="#ffffff", on_acc="#111114", acc_press="#d4d4d8", seg_on="rgba(255,255,255,0.18)",
        text="#f2f2f7", muted="#9d9db2", hint="#8a8aa0", err="#ff8a8d", hair="rgba(255,255,255,0.07)",
        chip_fill="rgba(255,255,255,0.055)", chip_edge="rgba(255,255,255,0.085)", chip_text="#e9e9f3",
        lead_text="#f2f2f4", lead_fill="rgba(255,255,255,0.12)", lead_edge="rgba(255,255,255,0.45)",
        act_text="#c9c9d9", act_hover_fill="rgba(255,255,255,0.085)", act_hover_text="#ffffff",
        act_press="rgba(255,255,255,0.14)", btn_fill="rgba(255,255,255,0.07)", btn_edge="rgba(255,255,255,0.11)",
        btn_hover="rgba(255,255,255,0.14)", seg_text="#d4d4e2", seg_fill="rgba(255,255,255,0.05)",
        seg_edge="rgba(255,255,255,0.10)", field_fill="rgba(0,0,0,0.35)", field_edge="rgba(255,255,255,0.14)",
        track="rgba(255,255,255,0.09)", menu_fill="#1b1b26", menu_edge="rgba(255,255,255,0.12)",
        menu_dis="#8a8aa0", sep="rgba(255,255,255,0.09)", check_text="#d4d4e2"),
    "light": dict(
        surface=(251, 251, 253, 250), edge=(0, 0, 0, 30), shadow=0.55, tile_fill=(0, 0, 0, 11),
        tile_edge=(0, 0, 0, 24), tile_fg="#3a3a4c", icon="#3a3a4c", key="#8a8aa0", accent_text="#1d7e60", go="#1d7e60", on_go="#ffffff", stop="#b02a30", stop_tile="#fbe3e4", stop_fill="rgba(201,52,58,0.08)", stop_edge="rgba(201,52,58,0.45)", acc="#1c1c20", acc_hi="#000000", on_acc="#ffffff", acc_press="#3a3a42", seg_on="rgba(0,0,0,0.12)",
        text="#1c1c28", muted="#626276", hint="#70708a", err="#b02a30", hair="rgba(0,0,0,0.08)",
        chip_fill="rgba(0,0,0,0.045)", chip_edge="rgba(0,0,0,0.10)", chip_text="#23232f",
        lead_text="#1c1c20", lead_fill="rgba(0,0,0,0.07)", lead_edge="rgba(0,0,0,0.50)",
        act_text="#3a3a4c", act_hover_fill="rgba(0,0,0,0.06)", act_hover_text="#111118",
        act_press="rgba(0,0,0,0.11)", btn_fill="rgba(0,0,0,0.05)", btn_edge="rgba(0,0,0,0.13)",
        btn_hover="rgba(0,0,0,0.09)", seg_text="#33334a", seg_fill="rgba(0,0,0,0.04)",
        seg_edge="rgba(0,0,0,0.12)", field_fill="rgba(0,0,0,0.04)", field_edge="rgba(0,0,0,0.18)",
        track="rgba(0,0,0,0.10)", menu_fill="#ffffff", menu_edge="rgba(0,0,0,0.14)",
        menu_dis="#8a8aa0", sep="rgba(0,0,0,0.09)", check_text="#33334a"),
}
THEME_NAME = "dark"
THEME = THEMES["dark"]

_CSS_T = """
* { font-family: '@F@'; }
QLabel#title { color: @text@; font-size: 13px; font-weight: 600; }
QLabel#sub { color: @muted@; font-size: 11px; }
QLabel#hint { color: @hint@; font-size: 11px; }
QLabel#err { color: @err@; font-size: 11px; }
QFrame#hair { background: @hair@; border: none; min-height: 1px; max-height: 1px; }
QPushButton#tile { color: @chip_text@; background: @chip_fill@; border: 1px solid @chip_edge@;
  border-radius: 8px; padding: 0 8px; min-height: 32px; max-height: 32px; font-size: 12px; font-weight: 600; text-align: left; }
QPushButton#tile:hover { background: @acc@; border-color: @acc_hi@; color: @on_acc@; }
QPushButton#tile:pressed { background: @acc_press@; }
QPushButton#tab { color: @muted@; background: transparent; border: none; border-bottom: 2px solid transparent;
  padding: 0 2px; min-height: 26px; font-size: 11px; font-weight: 600; }
QPushButton#tab:hover { color: @text@; }
QPushButton#tab[on="true"] { color: @text@; border-bottom-color: @acc@; }
QLabel#key { color: @muted@; font-size: 11px; }
QLabel#value { color: @text@; font-size: 11px; }
QPushButton#btn { color: @text@; background: @btn_fill@; border: 1px solid @btn_edge@;
  border-radius: 7px; padding: 0 12px; min-height: 26px; font-size: 11px; font-weight: 600; }
QPushButton#btn:hover { background: @btn_hover@; }
QPushButton#primary { color: @on_acc@; background: @acc@; border: 1px solid @acc@; border-radius: 7px;
  padding: 0 14px; min-height: 26px; font-size: 11px; font-weight: 600; }
QPushButton#primary:hover { background: @acc_press@; }
QPushButton#stop { color: @stop@; background: @stop_fill@; border: 1px solid @stop_edge@; border-radius: 7px; padding: 0 12px; min-height: 26px; font-size: 11px; font-weight: 600; }
QPushButton#stop:hover { background: @stop_edge@; }
QPushButton#seg { color: @seg_text@; background: @seg_fill@; border: 1px solid @seg_edge@;
  border-radius: 6px; padding: 0 9px; min-height: 26px; font-size: 11px; }
QPushButton#seg:checked { background: @seg_on@; border-color: @acc@; color: @text@; }
QLineEdit { color: @text@; background: @field_fill@; border: 1px solid @field_edge@; border-radius: 6px;
  padding: 3px 7px; font-size: 12px; selection-background-color: @acc@; selection-color: @on_acc@; }
QLineEdit:focus { border-color: @acc@; }
QCheckBox { color: @check_text@; font-size: 11px; }
QProgressBar { background: @track@; border: none; border-radius: 1px; max-height: 3px; min-height: 3px; }
QProgressBar::chunk { background: @go@; border-radius: 1px; }
QMenu { background: @menu_fill@; color: @text@; border: 1px solid @menu_edge@; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 5px; }
QMenu::item:selected { background: @acc@; color: @on_acc@; }
QMenu::item:disabled { color: @menu_dis@; }
QMenu::separator { height: 1px; background: @sep@; margin: 4px 6px; }
"""


def _css(font, mono):
    t = _CSS_T.replace("@F@", font).replace("@M@", mono).replace("@ACCENT@", ACCENT).replace("@HI@", ACCENT_HI)
    for k, v in THEME.items():
        if isinstance(v, str):
            t = t.replace("@%s@" % k, v)
    return t


CSS = _css(UI_FONT, MONO_FONT)


def system_theme():
    """'light' or 'dark' per the Windows 'app mode' setting (dark if unreadable)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return "light" if winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 1 else "dark"
    except OSError:
        return "dark"


def apply_theme(name):
    """Switch the module palette. Returns True if it changed (callers then re-apply CSS)."""
    global THEME, THEME_NAME, CSS
    if name not in THEMES or name == THEME_NAME:
        return False
    THEME, THEME_NAME = THEMES[name], name
    CSS = _css(UI_FONT, MONO_FONT)
    _TILES.clear()
    return True


def init_fonts():
    """Pick the nicest installed UI/mono faces (needs a QApplication). Rebuilds CSS for widgets created afterwards."""
    global UI_FONT, MONO_FONT, CSS
    from PySide6.QtGui import QFontDatabase
    fams = set(QFontDatabase.families())
    UI_FONT = next((f for f in ("Segoe UI Variable Text", "Segoe UI") if f in fams), UI_FONT)
    MONO_FONT = next((f for f in ("Cascadia Mono", "Consolas") if f in fams), MONO_FONT)
    CSS = _css(UI_FONT, MONO_FONT)


# App mark "Frame + Shift": crop corners (edit / trim / resize) around a green Shift arrow (convert).
# Sources: docs/assets/recaster-icon.svg. The small variant (no rim, thicker corners, bigger arrow) is used up to 32 px.
_ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="3" y="3" width="58" height="58" rx="15" fill="#1c1c20"/><rect x="3.8" y="3.8" width="56.4" height="56.4" rx="14.2" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="1.6"/><path d="M14 25V18a4 4 0 0 1 4-4h7M39 14h7a4 4 0 0 1 4 4v7M50 39v7a4 4 0 0 1-4 4h-7M25 50h-7a4 4 0 0 1-4-4v-7" fill="none" stroke="#f2f2f4" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/><path d="M32 20.5 L43 32 H37 V43.5 H27 V32 H21 Z" fill="#4fc29b" stroke="#4fc29b" stroke-width="3" stroke-linejoin="round"/></svg>"""
_ICON_SVG_SMALL = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect x="2" y="2" width="60" height="60" rx="14" fill="#1c1c20"/><path d="M12 24V17a5 5 0 0 1 5-5h7M40 12h7a5 5 0 0 1 5 5v7M52 40v7a5 5 0 0 1-5 5h-7M24 52h-7a5 5 0 0 1-5-5v-7" fill="none" stroke="#f2f2f4" stroke-width="6.5" stroke-linecap="round" stroke-linejoin="round"/><path d="M32 19.5 L44.5 32.5 H37.5 V44.5 H26.5 V32.5 H19.5 Z" fill="#4fc29b" stroke="#4fc29b" stroke-width="3" stroke-linejoin="round"/></svg>"""


def draw_icon(size=64):
    from PySide6.QtSvg import QSvgRenderer
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer((_ICON_SVG_SMALL if size <= 32 else _ICON_SVG).encode()).render(p)
    p.end()
    return pm


def app_icon():
    """QIcon with hand-picked pixmaps per size so the tray (16-32 px) gets the simplified mark."""
    ic = QIcon()
    for n in (16, 24, 32, 48, 64, 128, 256):
        ic.addPixmap(draw_icon(n))
    return ic


def glyph(name, color, size=16, dpr=2.0, w=1.6):
    """Small line icon drawn on a 16x16 grid (no font glyphs). Not cached: callers keep the pixmap."""
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(size / 16.0, size / 16.0)
    c = QColor(color)
    p.setPen(QPen(c, w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    P = QPointF
    if name == "trim":      # scissors
        p.drawEllipse(P(4.2, 12.0), 2.2, 2.2)
        p.drawEllipse(P(11.8, 12.0), 2.2, 2.2)
        p.drawLine(P(5.7, 10.3), P(12.6, 2.4))
        p.drawLine(P(10.3, 10.3), P(3.4, 2.4))
    elif name == "audio":   # note
        p.setBrush(c)
        p.drawEllipse(P(5.0, 12.0), 2.4, 1.9)
        p.setBrush(Qt.NoBrush)
        p.drawLine(P(7.3, 11.6), P(7.3, 2.8))
        pa = QPainterPath(P(7.3, 2.8))
        pa.cubicTo(P(10.0, 3.0), P(12.0, 4.2), P(12.2, 7.0))
        p.drawPath(pa)
    elif name == "compress":  # two chevrons squeezing a line
        pa = QPainterPath(P(5.5, 3.0)); pa.lineTo(P(8.0, 5.5)); pa.lineTo(P(10.5, 3.0))
        pb = QPainterPath(P(5.5, 13.0)); pb.lineTo(P(8.0, 10.5)); pb.lineTo(P(10.5, 13.0))
        p.drawPath(pa); p.drawPath(pb)
        p.drawLine(P(3.0, 8.0), P(13.0, 8.0))
    elif name == "share":   # paper plane
        pa = QPainterPath(P(14.0, 2.0)); pa.lineTo(P(2.2, 6.8)); pa.lineTo(P(6.6, 9.2)); pa.lineTo(P(9.2, 13.8)); pa.closeSubpath()
        p.drawPath(pa)
        p.drawLine(P(6.6, 9.2), P(14.0, 2.0))
    elif name == "resize":  # diagonal double arrow
        p.drawLine(P(3.5, 12.5), P(12.5, 3.5))
        pa = QPainterPath(P(3.0, 8.5)); pa.lineTo(P(3.0, 13.0)); pa.lineTo(P(7.5, 13.0))
        pb = QPainterPath(P(8.5, 3.0)); pb.lineTo(P(13.0, 3.0)); pb.lineTo(P(13.0, 7.5))
        p.drawPath(pa); p.drawPath(pb)
    elif name == "check":
        p.setPen(QPen(c, w + 0.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        pa = QPainterPath(P(3.2, 8.6)); pa.lineTo(P(6.6, 12.0)); pa.lineTo(P(12.8, 4.6))
        p.drawPath(pa)
    elif name == "cross":
        p.drawLine(P(4.0, 4.0), P(12.0, 12.0))
        p.drawLine(P(12.0, 4.0), P(4.0, 12.0))
    elif name == "spinner":
        p.drawArc(QRectF(2.6, 2.6, 10.8, 10.8), 90 * 16, -250 * 16)
    p.end()
    return pm


_TILES = {}


def tile(text=None, icon=None, fg=None, solid=None, size=36, dpr=2.0):
    """Flat rounded tile with a short mono label or a drawn icon. Cached (bounded; cleared on theme change)."""
    fg = fg or THEME["tile_fg"]
    key = (text, icon, fg, solid, size)
    if key in _TILES:
        return _TILES[key]
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    if solid:
        p.setBrush(QColor(solid))
        p.setPen(Qt.NoPen)
    else:
        p.setBrush(QColor(*THEME["tile_fill"]))
        p.setPen(QColor(*THEME["tile_edge"]))
    p.drawRoundedRect(QRectF(0.5, 0.5, size - 1, size - 1), 9, 9)
    if text:
        p.setPen(QColor(fg))
        f = QFont(MONO_FONT)
        f.setBold(True)
        f.setPixelSize(10 if len(text) > 4 else 11 if len(text) > 1 else 15)
        p.setFont(f)
        p.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, text)
    p.end()
    if icon:
        g = glyph(icon, fg, 18, dpr, w=1.7)
        q = QPainter(pm)
        q.drawPixmap(QPointF((size - 18) / 2, (size - 18) / 2), g)
        q.end()
    if len(_TILES) < 96:
        _TILES[key] = pm
    return pm


def badge(text, color, size=34, dpr=2.0):
    return tile(text=text, fg=color, size=size, dpr=dpr)


def digit_pm(n, size=11, dpr=2.0):
    """Quiet key hint drawn next to a format chip (Shift+n)."""
    pm = QPixmap(int(8 * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setPen(QColor(THEME["key"]))
    f = QFont(MONO_FONT)
    f.setPixelSize(11)
    p.setFont(f)
    p.drawText(QRectF(0, -1, 8, size), Qt.AlignCenter, str(n))
    p.end()
    return pm


def ext_badge(ext):
    return tile(text=ext.upper()[:4])


def _human(n):
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024


# ---------------- thumbnails (images only) ----------------
THUMB_EXTS = {"jpg", "jpeg", "png", "webp", "bmp"}  # never videos, never GIFs; nothing is ever opened for video


class Thumbs(QObject):
    """One background thread, newest request wins, tiny LRU cache. Pillow is imported on first use."""
    ready = Signal(str, QImage)

    def __init__(self):
        super().__init__()
        self.cv = threading.Condition()
        self.req = None
        self.cache = OrderedDict()
        self.thread = None

    def request(self, path):
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        if ext not in THUMB_EXTS:
            return
        try:
            st = os.stat(path)
        except OSError:
            return
        if st.st_size > 40 * 1024 * 1024:
            return
        key = (path, st.st_mtime_ns, st.st_size)
        if key in self.cache:
            self.cache.move_to_end(key)
            self.ready.emit(path, self.cache[key])
            return
        with self.cv:
            self.req = key
            self.cv.notify()
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True, name="thumbs")
            self.thread.start()

    def _run(self):
        while True:
            with self.cv:
                while self.req is None:
                    self.cv.wait()
                key, self.req = self.req, None
            try:
                img = self._make(key[0])
            except Exception:
                img = None
            if img is not None:
                self.cache[key] = img
                while len(self.cache) > 32:
                    self.cache.popitem(last=False)
                self.ready.emit(key[0], img)

    @staticmethod
    def _make(path):
        from PIL import Image
        Image.MAX_IMAGE_PIXELS = engine.MAX_PIXELS
        with Image.open(path) as im:
            if im.size[0] * im.size[1] > 80_000_000:
                return None
            im.draft("RGB", (136, 136))
            im.thumbnail((68, 68))
            im = im.convert("RGBA")
            w, h = im.size
            data = im.tobytes()
        return QImage(data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


def rounded_thumb(img, size=36, dpr=2.0):
    pm = QPixmap(int(size * dpr), int(size * dpr))
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), 9, 9)
    p.setClipPath(path)
    w, h = img.width(), img.height()
    s = max(size / w, size / h)
    tw, th = w * s, h * s
    p.drawImage(QRectF((size - tw) / 2, (size - th) / 2, tw, th), img)
    p.end()
    return pm


# ---------------- popup ----------------
class Frame(QWidget):
    """Frameless, translucent rounded panel with a soft drop shadow painted into a transparent margin."""
    _dir = 1

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        panel = QRectF(self.rect()).adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        for i in range(1, 9):   # offset, stepped blur: darker and tighter near the panel
            r = panel.adjusted(-i * 1.35, -i * 1.35 + 3, i * 1.35, i * 1.35 + 3)
            sp = QPainterPath()
            sp.addRoundedRect(r, 12 + i, 12 + i)
            p.fillPath(sp, QColor(0, 0, 0, int((11 - i if i < 8 else 3) * THEME["shadow"])))
        path = QPainterPath()
        path.addRoundedRect(panel.adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        p.fillPath(path, QColor(*THEME["surface"]))
        p.setPen(QColor(*THEME["edge"]))
        p.drawPath(path)

    _css_name = "dark"

    def refresh_theme(self):
        """Follow the Windows light/dark setting; cheap (one registry read) so it runs on every show."""
        apply_theme(system_theme())
        if self._css_name != THEME_NAME:
            self._css_name = THEME_NAME
            for w in [self] + self.findChildren(QWidget):   # a widget never polished would keep the old colours
                w.ensurePolished()
            self.setStyleSheet(CSS)
            self._retheme()

    def _retheme(self):
        pass

    def _avail(self, pos):
        return (QApplication.screenAt(pos) or QApplication.primaryScreen()).availableGeometry()

    def place_near(self, pos):
        self._dir = 1
        g = self._avail(pos)
        x = min(pos.x() + 12 - SHADOW, g.right() - self.width() + SHADOW - 8)
        y = pos.y() + 18 - SHADOW
        if y + self.height() - SHADOW > g.bottom():
            y = pos.y() - self.height() + SHADOW - 12
        self.move(max(g.left() + 4 - SHADOW, x), max(g.top() + 4 - SHADOW, y))

    def place_anchored(self, pos, top, bottom):
        """Put the panel flush against the hovered file (top/bottom in logical px) so the pointer can travel from
        file to panel without ever leaving the combined hover zone."""
        g = self._avail(pos)
        pw, ph = self.width() - 2 * SHADOW, self.height() - 2 * SHADOW
        left = max(g.left() + 4, min(pos.x() - 30, g.right() - pw - 8))
        ptop = min(pos.y() + 12, int(bottom) - 3)
        self._dir = 1
        if ptop + ph > g.bottom() - 6:          # no room below: sit above the file instead
            ptop = int(top) + 3 - ph
            self._dir = -1
        ptop = max(g.top() + 4, ptop)
        self.move(left - SHADOW, ptop - SHADOW)

    def clamp(self):
        g = self._avail(self.geometry().center())
        x = max(g.left() + 4 - SHADOW, min(self.x(), g.right() - self.width() + SHADOW - 8))
        y = max(g.top() + 4 - SHADOW, min(self.y(), g.bottom() - self.height() + SHADOW - 8))
        self.move(x, y)


TAB_NAMES = {"top": "Most used", "convert": "Convert", "share": "Share", "edit": "Edit", "info": "Info"}
MENUS = {"resize": ("Resize", ("a:1080", "a:720", "a:480", "a:r75", "a:r50", "a:r25")),
         "rotate": ("Rotate", ("a:rotr", "a:rotl", "a:rot180"))}
SHARE_ORDER = ("a:wa", "a:discord", "a:twitter", "a:email", "a:square", "a:web")


def button_label(t):
    """Text for a target standing on its own (the Most used tab)."""
    if t.startswith("menu:"):
        return MENUS[t[5:]][0] + "…"
    if t.startswith("a:"):
        if t in ("a:1080", "a:720", "a:480"):
            return "Resize " + engine.label(t)
        return {"a:trim": "Trim…"}.get(t) or engine.label(t)
    return "To " + t.upper()


def build_tabs(targets, actions, top):
    """-> {tab: [(id, label)]} in display order. Empty tabs are left out; "info" is always there. Pure."""
    acts = set(actions)
    tabs = {}
    if top:
        tabs["top"] = [(t, button_label(t)) for t in top][:6]
    if targets:
        tabs["convert"] = [(t, t.upper()) for t in targets][:9]
    share = [(a, engine.label(a)) for a in SHARE_ORDER if a in acts]
    if share:
        tabs["share"] = share
    edit = [(a, button_label(a)) for a in ("a:trim", "a:compress", "a:small", "a:pages", "a:split") if a in acts]
    edit += [("menu:" + key, name + "…") for key, (name, ids) in MENUS.items() if acts.intersection(ids)]
    edit += [(a, engine.label(a)) for a in ("a:strip", "a:size") if a in acts]
    if edit:
        tabs["edit"] = edit[:6]
    tabs["info"] = []
    return tabs


class TabButton(QPushButton):
    """A tab that opens as soon as the pointer is on it (no click needed)."""
    entered = Signal(str)

    def __init__(self, key):
        super().__init__(TAB_NAMES[key], objectName="tab")
        self.key = key
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.clicked.connect(lambda: self.entered.emit(self.key))

    def enterEvent(self, e):
        self.entered.emit(self.key)
        super().enterEvent(e)


class Popup(Frame):
    pick = Signal(str)          # target id
    cancel_clicked = Signal()
    reveal = Signal()
    open_file = Signal()
    active = Signal(int)        # entered "pick" with N number-key targets: register Shift+1..N
    inactive = Signal()         # left the "pick" state (hide, dismiss, progress...): release the Shift+digit keys

    info_wanted = Signal(str)   # the Info tab was opened for this path
    sha_wanted = Signal(str)

    BODY_W, BODY_H = 308, 136   # fixed, so the popup never changes size (or moves) when you switch tabs

    def __init__(self):
        super().__init__()
        init_fonts()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint |
                            Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self._css_name = THEME_NAME
        self.setStyleSheet(CSS)
        lay = self.lay = QVBoxLayout(self)
        lay.setContentsMargins(SHADOW + 14, SHADOW + 12, SHADOW + 14, SHADOW + 14)
        lay.setSpacing(9)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)

        head = QHBoxLayout()
        head.setSpacing(11)
        self.icon = QLabel()
        self.icon.setFixedSize(36, 36)
        head.addWidget(self.icon)
        tcol = QVBoxLayout()
        tcol.setSpacing(1)
        self.title = QLabel(objectName="title")
        self.title.setMinimumWidth(200)
        self.sub = QLabel(objectName="sub")
        tcol.addWidget(self.title)
        tcol.addWidget(self.sub)
        head.addLayout(tcol, 1)
        lay.addLayout(head)

        self.hair1 = self._hair()
        self.tabbar = QWidget()
        self.tabbar.setFixedWidth(self.BODY_W)
        row = QHBoxLayout(self.tabbar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.tab_btns = {}
        for key in TAB_NAMES:
            b = TabButton(key)
            b.entered.connect(self.show_tab)
            row.addWidget(b)
            self.tab_btns[key] = b
        row.addStretch(1)
        lay.addWidget(self.tabbar)

        self.body = QWidget()
        self.body.setFixedSize(self.BODY_W, self.BODY_H)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)
        self.grid_box = QWidget()
        self.grid = QGridLayout(self.grid_box)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(6)
        bl.addWidget(self.grid_box)
        self.info_box = QWidget()
        ig = QGridLayout(self.info_box)
        ig.setContentsMargins(0, 0, 0, 0)
        ig.setHorizontalSpacing(12)
        ig.setVerticalSpacing(1)
        ig.setColumnStretch(1, 1)
        self.info_rows = []
        for i in range(6):
            k, v = QLabel(objectName="key"), QLabel(objectName="value")
            ig.addWidget(k, i, 0)
            ig.addWidget(v, i, 1)
            self.info_rows.append((k, v))
        self.btn_sha = QPushButton("Copy SHA-256", objectName="btn")
        self.btn_sha.setCursor(Qt.PointingHandCursor)
        self.btn_sha.setFocusPolicy(Qt.NoFocus)
        self.btn_sha.clicked.connect(lambda: self.sha_wanted.emit(self.path))
        ig.addWidget(self.btn_sha, 6, 0, 1, 2, Qt.AlignLeft)
        bl.addWidget(self.info_box)
        bl.addStretch(1)
        self.foot = QLabel("Saves a copy and puts it on your clipboard", objectName="hint")
        bl.addWidget(self.foot)
        lay.addWidget(self.body)
        self.chips = []
        self._button(8)                       # the whole pool up front (never more than 9 buttons)
        for b in self.chips:
            self.grid.addWidget(b, 0, 0)
            b.hide()
        self.tabs, self.tab, self.files = {}, "top", []

        # progress / done row
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedWidth(250)
        lay.addWidget(self.bar)
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_cancel = QPushButton("Cancel", objectName="stop")
        self.btn_cancel.setCursor(Qt.PointingHandCursor)
        self.btn_cancel.clicked.connect(self.cancel_clicked.emit)
        self.btn_show = QPushButton("Show in folder", objectName="btn")
        self.btn_show.setCursor(Qt.PointingHandCursor)
        self.btn_show.clicked.connect(self.reveal.emit)
        self.btn_open = QPushButton("Open file", objectName="primary")
        self.btn_open.setCursor(Qt.PointingHandCursor)
        self.btn_open.clicked.connect(self.open_file.emit)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_show)
        btns.addWidget(self.btn_open)
        lay.addLayout(btns)

        self.menus = {}
        for key, (_, ids) in MENUS.items():
            m = self.menus[key] = QMenu(self)
            m.setStyleSheet(CSS)
            for t in ids:
                a = m.addAction(button_label(t))
                a.setData(t)
                a.triggered.connect(lambda _=False, t=t: self.pick.emit(t))
        self.actions_ok = set()
        self.menu_open = False

        # One authored moment: a soft 175 ms fade + 4 px settle toward the file on enter, a quicker 125 ms fade on leave.
        # The popup is logically gone the instant the pointer leaves (state flips at once); only the paint fades.
        self.fx = QGraphicsOpacityEffect(self)
        self.fx.setEnabled(False)
        self.setGraphicsEffect(self.fx)
        self.a_op = QPropertyAnimation(self.fx, b"opacity", self)
        self.a_op.setDuration(175)
        self.a_op.setEasingCurve(QEasingCurve.OutCubic)
        self.a_pos = QPropertyAnimation(self, b"pos", self)
        self.a_pos.setDuration(175)
        self.a_pos.setEasingCurve(QEasingCurve.OutCubic)
        self.anim = QParallelAnimationGroup(self)
        self.anim.addAnimation(self.a_op)
        self.anim.addAnimation(self.a_pos)
        self.anim.finished.connect(lambda: self.fx.setEnabled(False))  # paint directly once settled
        self.a_out = QPropertyAnimation(self.fx, b"opacity", self)
        self.a_out.setDuration(125)
        self.a_out.setEasingCurve(QEasingCurve.OutCubic)
        self.a_out.finished.connect(self._faded_out)
        self.fading = False
        self._dir = 1           # +1: panel sits below the file (settles downward), -1: above
        self.openable = False
        self.key_ids = []       # targets reachable with Shift+1..9, in chip order

        self.state = "hidden"   # pick | progress | done
        self.busy = False
        self.batch_id = None
        self.reveal_path = None
        self.path = None
        self.hide_timer = QTimer(self, singleShot=True, interval=4000)
        self.hide_timer.timeout.connect(self.hide)

    def pick_index(self, i):
        """Shift+digit: press the i-th button of the open tab."""
        if self.state == "pick" and 0 <= i < len(self.key_ids):
            self._choose(self.key_ids[i], self.chips[i])

    def _retheme(self):
        for m in self.menus.values():
            m.setStyleSheet(CSS)

    def _hair(self):
        h = QFrame(objectName="hair")
        h.setFixedHeight(1)
        self.lay.addWidget(h)
        return h

    # ---- tabs and buttons ----
    def _choose(self, t, button):
        if not t.startswith("menu:"):
            self.pick.emit(t)
            return
        m = self.menus[t[5:]]
        for a in m.actions():
            a.setVisible(a.data() in self.actions_ok)
        self.menu_open = True
        try:
            m.exec(button.mapToGlobal(QPoint(0, button.height() + 2)))
        finally:
            self.menu_open = False

    def _button(self, i):
        while len(self.chips) <= i:
            b = QPushButton(objectName="tile")
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.NoFocus)
            b.setIconSize(QSize(8, 11))
            b.clicked.connect(lambda _=False, b=b: self._choose(b.property("t"), b))
            self.chips.append(b)
        return self.chips[i]

    def show_tab(self, key):
        if key not in self.tabs or self.menu_open:
            return
        self.tab = key
        for k, b in self.tab_btns.items():
            on = "true" if k == key else "false"
            if b.property("on") != on:
                b.setProperty("on", on)
                b.style().unpolish(b)
                b.style().polish(b)
        items = self.tabs[key]
        cols = 3 if len(items) > 6 else 2
        width = (self.BODY_W - 6 * (cols - 1)) // cols
        for b in self.chips:
            self.grid.removeWidget(b)
            b.hide()
        self.grid_box.setVisible(key != "info")
        self.info_box.setVisible(key == "info")
        self.foot.setVisible(key == "share")
        for i, (t, text) in enumerate(items):
            b = self._button(i)
            b.setText(" " + text)
            b.setProperty("t", t)
            b.setIcon(QIcon(digit_pm(i + 1)))
            b.setFixedWidth(width)
            self.grid.addWidget(b, i // cols, i % cols, Qt.AlignLeft)
            b.show()
        self.key_ids = [t for t, _ in items][:9]
        if self.state == "pick":
            self.active.emit(len(self.key_ids))
        if key == "info":
            self.btn_sha.setVisible(len(self.files) == 1)
            self.set_info(self.path, [("", "Reading…")])
            self.info_wanted.emit(self.path)

    def set_info(self, path, rows):
        if path != self.path:
            return
        for i, (k, v) in enumerate(self.info_rows):
            have = i < len(rows)
            k.setVisible(have)
            v.setVisible(have)
            if have:
                k.setText(rows[i][0])
                v.setText(rows[i][1])

    def _set_mode(self, mode):
        picking = mode == "pick"
        self.hair1.setVisible(picking)
        self.tabbar.setVisible(picking)
        self.body.setVisible(picking)
        self.bar.setVisible(mode == "progress")
        self.btn_cancel.setVisible(mode == "progress")
        self.btn_show.setVisible(mode == "done" and bool(self.reveal_path))
        self.btn_open.setVisible(mode == "done" and bool(self.reveal_path) and self.openable)
        self.state = mode
        self.busy = mode == "progress"
        if not picking:
            self.key_ids = []
            self.inactive.emit()

    def show_for(self, path, files, targets, actions, pos, size_text="", anchor=None, top=()):
        """files: list of paths (len>1 = batch). anchor = (file_top, file_bottom) in logical px, or None.
        top: the ids for the "Most used" tab, which opens first."""
        self.refresh_theme()
        self.hide_timer.stop()
        self.reveal_path = None
        self.batch_id = None
        self.path = path
        self.files = list(files)
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        if len(files) > 1:
            exts = {os.path.splitext(f)[1].lower().lstrip(".") for f in files}
            self.title.setText(f"{len(files)} files selected")
            self.sub.setText(" · ".join(sorted(e.upper() for e in exts))[:40])
            self.icon.setPixmap(tile(text=str(len(files)) if len(files) < 1000 else "999+", fg=THEME["on_acc"], solid=THEME["acc"]))
        else:
            name = os.path.basename(path)
            self.title.setText(name if len(name) <= 38 else name[:24] + "…" + name[-12:])
            self.sub.setText(f"{ext.upper()}  ·  {size_text}" if size_text else ext.upper())
            self.icon.setPixmap(ext_badge(ext))
        self.actions_ok = set(actions)
        self.tabs = build_tabs(targets, actions, top)
        for k, b in self.tab_btns.items():
            b.setVisible(k in self.tabs)
        self._set_mode("pick")
        self.show_tab(next(iter(self.tabs)))
        self.adjustSize()
        if anchor:
            self.place_anchored(pos, *anchor)
        else:
            self.place_near(pos)
        self._animate_in()

    def set_thumb(self, path, img):
        if self.state == "pick" and path == self.path and not img.isNull():
            self.icon.setPixmap(rounded_thumb(img))

    def _animate_in(self):
        self.anim.stop()
        self.a_out.stop()
        self.fading = False
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        end = self.pos()
        start_op = self.fx.opacity() if (self.isVisible() and self.fx.isEnabled()) else 0.0
        self.fx.setEnabled(True)
        self.fx.setOpacity(start_op)
        self.a_op.setStartValue(start_op)
        self.a_op.setEndValue(1.0)
        start = end + QPoint(0, -4 * self._dir)
        self.a_pos.setStartValue(start)
        self.a_pos.setEndValue(end)
        self.move(start)
        self.show()
        self.raise_()
        self.anim.start()

    def dismiss(self):
        """Leave the popup: logically gone at once (lookups and re-show work immediately), paint fades 125 ms."""
        if not self.isVisible() or self.fading:
            return
        self.hide_timer.stop()
        self.anim.stop()
        self.key_ids = []
        self.inactive.emit()
        self.fading = True
        self.state, self.busy = "hidden", False
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)   # clicks fall through while fading
        cur = self.fx.opacity() if self.fx.isEnabled() else 1.0
        self.fx.setEnabled(True)
        self.a_out.setStartValue(cur)
        self.a_out.setEndValue(0.0)
        self.a_out.start()

    def _faded_out(self):
        if self.fading:
            self.hide()

    def show_progress(self, batch_id, title, sub, frac=0.0, pos=None):
        self.hide_timer.stop()
        self.batch_id = batch_id
        self.reveal_path = None
        self.refresh_theme()
        self.icon.setPixmap(tile(icon="spinner", fg=THEME["go"]))
        self.title.setText(title)
        self.sub.setText(sub)
        self.bar.setValue(int(frac * 1000))
        self._set_mode("progress")
        self.adjustSize()
        if pos is not None and not self.isVisible():
            self.place_near(pos)
            self._animate_in()
        else:
            self.clamp()

    def update_progress(self, title, sub, frac):
        if self.state != "progress":
            return
        self.title.setText(title)
        self.sub.setText(sub)
        self.bar.setValue(int(frac * 1000))

    def show_done(self, ok, title, sub, reveal_path=None, openable=False, hold=0):
        self.reveal_path = reveal_path
        self.openable = bool(openable and ok)
        self.icon.setPixmap(tile(icon="check", fg=THEME["on_go"], solid=THEME["go"]) if ok
                            else tile(icon="cross", fg=THEME["stop"], solid=THEME["stop_tile"]))
        self.title.setText(title if len(title) <= 44 else title[:30] + "…" + title[-12:])
        self.sub.setText(sub)
        self._set_mode("done")
        self.adjustSize()
        self.clamp()
        self.hide_timer.setInterval(hold or (3000 if ok else 4500))
        self.hide_timer.start()

    def hideEvent(self, e):
        # Hiding mid-job (Esc) just detaches the popup; the job continues and a toast reports it.
        self.state, self.busy, self.batch_id = "hidden", False, None
        self.hide_timer.stop()
        self.anim.stop()
        self.a_out.stop()
        self.fading = False
        self.key_ids = []
        self.inactive.emit()
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        super().hideEvent(e)


# ---------------- trim panel ----------------
class TrimPanel(Frame):
    """Compact trim form. Needs keyboard focus, so it's a separate (activating) window. No preview of any kind."""
    accepted = Signal(dict)

    MODES = [("start", "Cut start"), ("end", "Cut end"), ("range", "Keep range")]

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        init_fonts()
        self._css_name = THEME_NAME
        self.setStyleSheet(CSS)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SHADOW + 14, SHADOW + 12, SHADOW + 14, SHADOW + 12)
        lay.setSpacing(8)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)
        head = QHBoxLayout()
        head.setSpacing(9)
        ic = QLabel()
        ic.setPixmap(tile(icon="trim"))
        ic.setFixedSize(36, 36)
        self._ic = ic
        head.addWidget(ic)
        tcol = QVBoxLayout()
        tcol.setSpacing(0)
        self.title = QLabel(objectName="title")
        self.sub = QLabel(objectName="sub")
        tcol.addWidget(self.title)
        tcol.addWidget(self.sub)
        head.addLayout(tcol, 1)
        lay.addLayout(head)

        seg = QHBoxLayout()
        seg.setSpacing(4)
        self.group = QButtonGroup(self)
        self.seg_btns = {}
        for i, (m, text) in enumerate(self.MODES):
            b = QPushButton(text, objectName="seg", checkable=True)
            b.setFocusPolicy(Qt.NoFocus)
            self.group.addButton(b, i)
            seg.addWidget(b)
            self.seg_btns[m] = b
        self.group.idClicked.connect(lambda i: self.set_mode(self.MODES[i][0]))
        lay.addLayout(seg)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.la = QLabel(objectName="sub")
        self.ea = QLineEdit()
        self.lb = QLabel("to", objectName="sub")
        self.eb = QLineEdit()
        for e in (self.ea, self.eb):
            e.setFixedWidth(78)
            e.setPlaceholderText("s or mm:ss")
            e.setMaxLength(14)
            e.returnPressed.connect(self.accept)
            e.textChanged.connect(lambda _: self.err.setText(""))
        row.addWidget(self.la)
        row.addWidget(self.ea)
        row.addWidget(self.lb)
        row.addWidget(self.eb)
        row.addStretch(1)
        lay.addLayout(row)

        self.precise = QCheckBox("Precise (re-encode)")
        self.precise.setToolTip("Off: instant stream copy. Video cuts snap to the nearest earlier keyframe, so the\n"
                                "start can be up to a few seconds early.\nOn: frame-accurate cut, but re-encodes "
                                "(slower, NVENC if available).")
        lay.addWidget(self.precise)
        self.err = QLabel(objectName="err")
        lay.addWidget(self.err)
        btns = QHBoxLayout()
        btns.addStretch(1)
        bc = QPushButton("Cancel", objectName="btn")
        bc.clicked.connect(self.hide)
        self.ok = QPushButton("Trim", objectName="primary")
        self.ok.clicked.connect(self.accept)
        btns.addWidget(bc)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.hide)
        self.duration = 0.0
        self.files = []
        self.mode = "start"

    def _retheme(self):
        self._ic.setPixmap(tile(icon="trim"))

    def open_for(self, files, pos, precise_default):
        self.refresh_theme()
        self.files = list(files)
        self.duration = 0.0
        name = os.path.basename(files[0])
        self.title.setText(f"Trim  {len(files)} files" if len(files) > 1 else
                           "Trim  " + (name if len(name) <= 34 else name[:22] + "…" + name[-10:]))
        self.sub.setText("Duration: reading…")
        self.ea.clear()
        self.eb.clear()
        self.err.setText("")
        self.precise.setChecked(precise_default)
        self.set_mode(self.mode)
        self.adjustSize()
        self.place_near(pos)
        self.show()
        self.raise_()
        self.activateWindow()
        self.ea.setFocus()

    def set_duration(self, path, dur):
        if self.isVisible() and self.files and path == self.files[0]:
            self.duration = dur
            if dur > 0:
                self.sub.setText(f"Duration {engine.fmt_time(dur)}" + ("  (first file)" if len(self.files) > 1 else ""))
            else:
                self.sub.setText("Duration unknown")

    def set_mode(self, m):
        self.mode = m
        self.seg_btns[m].setChecked(True)
        self.la.setText({"start": "Remove first", "end": "Remove last", "range": "From"}[m])
        self.lb.setVisible(m == "range")
        self.eb.setVisible(m == "range")
        self.ea.setFocus()
        self.adjustSize()

    def accept(self):
        try:
            a = engine.parse_time(self.ea.text())
            b = engine.parse_time(self.eb.text()) if self.mode == "range" else 0.0
            if self.mode == "range" and b <= a:
                raise engine.BadInput("End must be after start")
            if self.duration > 0 and len(self.files) == 1:
                engine.trim_range(self.mode, a, b, self.duration)
        except engine.BadInput as e:
            self.err.setText(str(e))
            self.adjustSize()
            return
        self.hide()
        self.accepted.emit({"mode": self.mode, "a": a, "b": b, "precise": self.precise.isChecked()})


# ---------------- "under a size" / "pick pages" panel ----------------
class AskPanel(Frame):
    """One question, a few ready answers, one text field. Needs keyboard focus, like the Trim panel."""
    accepted = Signal(str, dict)            # target, opts

    SIZES = ["100 KB", "200 KB", "500 KB", "1 MB", "5 MB"]
    KINDS = {"a:size": ("Make it fit under", "or type: 300 KB, 2 MB", "Make it fit"),
             "a:pages": ("Which pages to keep?", "e.g. 1-3, 5", "Save pages")}

    def __init__(self):
        super().__init__()
        self.setWindowFlags(Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        init_fonts()
        self._css_name = THEME_NAME
        self.setStyleSheet(CSS)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(SHADOW + 14, SHADOW + 12, SHADOW + 14, SHADOW + 12)
        lay.setSpacing(8)
        lay.setSizeConstraint(QVBoxLayout.SetFixedSize)
        self.title = QLabel(objectName="title")
        self.sub = QLabel(objectName="sub")
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        self.presets = QWidget()
        pr = QHBoxLayout(self.presets)
        pr.setContentsMargins(0, 0, 0, 0)
        pr.setSpacing(4)
        for text in self.SIZES:
            b = QPushButton(text, objectName="seg")
            b.setFocusPolicy(Qt.NoFocus)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, t=text: (self.edit.setText(t), self.accept()))
            pr.addWidget(b)
        lay.addWidget(self.presets)
        self.edit = QLineEdit()
        self.edit.setMinimumWidth(260)
        self.edit.setMaxLength(60)
        self.edit.returnPressed.connect(self.accept)
        self.edit.textChanged.connect(lambda _: self.err.setText(""))
        lay.addWidget(self.edit)
        self.err = QLabel(objectName="err")
        lay.addWidget(self.err)
        btns = QHBoxLayout()
        btns.addStretch(1)
        bc = QPushButton("Cancel", objectName="btn")
        bc.clicked.connect(self.hide)
        self.ok = QPushButton(objectName="primary")
        self.ok.clicked.connect(self.accept)
        btns.addWidget(bc)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=self.hide)
        self.target, self.files = "a:size", []

    def open_for(self, target, files, pos):
        self.refresh_theme()
        self.target, self.files = target, list(files)
        title, hint, ok = self.KINDS[target]
        self.title.setText(title)
        name = os.path.basename(files[0])
        self.sub.setText(f"{len(files)} files" if len(files) > 1 else
                         (name if len(name) <= 40 else name[:26] + "…" + name[-12:]))
        self.presets.setVisible(target == "a:size")
        self.edit.setPlaceholderText(hint)
        self.edit.clear()
        self.err.setText("")
        self.ok.setText(ok)
        self.adjustSize()
        self.place_near(pos)
        self.show()
        self.raise_()
        self.activateWindow()
        self.edit.setFocus()

    def accept(self):
        import extras
        text = self.edit.text()
        try:
            if self.target == "a:size":
                opts = {"bytes": extras.parse_size(text)}
            else:
                extras.parse_pages(text)
                opts = {"pages": text}
        except engine.BadInput as e:
            self.err.setText(str(e))
            self.adjustSize()
            return
        self.hide()
        self.accepted.emit(self.target, opts)


# ---------------- settings ----------------
# The single source of truth for the Settings dialog AND the generated settings documentation
# (tools/gen_docs_data.py reads this table). key: (label, tooltip / plain-language explanation)
SETTINGS_TEXT = {
    "hover_enabled": ("Show the popup when I hold Shift over a file",
                      "Turn this off to pause Recaster without quitting it (same as tray > Pause the Shift "
                      "popup). The right-click menu keeps working."),
    "thumbnails": ("Show a small preview for pictures in the popup",
                   "JPG, PNG, WEBP and BMP files under 40 MB get a tiny preview, made on this PC. Videos and GIFs "
                   "never get one and are never opened for a preview."),
    "trim_precise": ("Trim: frame-accurate cut by default (slower)",
                     "Off: Trim copies the streams, which is instant, but a video cut can start up to a few "
                     "seconds early (at the previous keyframe).\nOn: re-encodes for an exact cut. You can still "
                     "switch this per trim in the Trim panel."),
    "after_convert": ("After a successful conversion, the original file",
                      "Keep it (default), or move it to the Recycle Bin so you can still restore it. Only applies to "
                      "format conversions (for example HEIC to JPG), never to Trim, Compress, Resize or audio "
                      "extraction, and never if the new file is missing or empty."),
    "notify": ("Notifications",
               "Smart: a Windows notification for batches, right-click jobs, or when the popup was already "
               "closed.\nAlways: after every job. Never: no notifications (the popup still shows the result)."),
    "update_check": ("Tell me when a new version is out",
                     "Off by default. When on, Recaster looks at its own website once a day and shows a "
                     "short list of what's new. It never installs anything by itself and sends nothing about you or "
                     "your files. Converting stays 100% offline either way."),
    "image_workers": ("Pictures/PDF/documents converted at the same time",
                      "How many image, PDF and Pandoc jobs run in parallel. Higher is faster for big batches but "
                      "uses more CPU and memory. Office files always run one at a time."),
    "video_workers": ("Videos/audio converted at the same time",
                      "1 is best for most PCs. 2 can be faster on strong CPUs; NVIDIA GPUs limit how many "
                      "encodes can run at once."),
    "compress_crf": ("Compress: quality (CRF, lower = better)",
                     "Used by the Compress action. 18 = near-original quality, big file. 28 (default) = good "
                     "for sharing. 35 = smallest, visibly softer."),
}
NOTIFY_CHOICES = [("smart", "Smart (recommended)"), ("always", "Always"), ("never", "Never")]
AFTER_CHOICES = [("keep", "Keep it (recommended)"), ("recycle", "Move it to the Recycle Bin")]


class SettingsDialog(QDialog):
    def __init__(self, prefs, on_saved, on_pandoc=None):
        super().__init__()
        self.setWindowTitle("Recaster settings")
        self.setWindowIcon(app_icon())
        self.setStyleSheet("QDialog{background:#18181b;} QLabel,QCheckBox{color:#e4e4e7;font:12px 'Segoe UI';}"
                           "QLabel#hint{color:#a1a1aa;font:11px 'Segoe UI';}"
                           "QLabel#sect{color:#d4d4d8;font:700 11px 'Segoe UI';}"
                           "QComboBox,QSpinBox{color:#f4f4f5;background:#27272a;border:1px solid #3f3f46;"
                           "border-radius:5px;padding:3px 6px;font:12px 'Segoe UI';}"
                           "QComboBox QAbstractItemView{color:#f4f4f5;background:#27272a;"
                           "selection-background-color:#f2f2f4;selection-color:#111114;}"
                           "QPushButton{color:#f4f4f5;background:#3f3f46;border:none;border-radius:6px;padding:5px 14px;}"
                           "QPushButton:hover{background:#f2f2f4;color:#111114;} QPushButton:focus{border:1px solid #d4d4d8;}"
                           "QToolTip{color:#f4f4f5;background:#27272a;border:1px solid #3f3f46;}")
        self.prefs, self.on_saved, self.on_pandoc = prefs, on_saved, on_pandoc
        T = SETTINGS_TEXT
        f = QFormLayout(self)
        f.setVerticalSpacing(9)

        def check(key):
            c = QCheckBox(T[key][0])
            c.setToolTip(T[key][1])
            c.setAccessibleDescription(T[key][1])
            return c

        def row(key, w):
            lab = QLabel(T[key][0])
            lab.setToolTip(T[key][1])
            w.setToolTip(T[key][1])
            w.setAccessibleName(T[key][0])
            w.setAccessibleDescription(T[key][1])
            lab.setBuddy(w)
            f.addRow(lab, w)

        self.hover = check("hover_enabled")
        self.thumbs = check("thumbnails")
        self.precise = check("trim_precise")
        self.updates = check("update_check")
        self.notify = QComboBox()
        for v, text in NOTIFY_CHOICES:
            self.notify.addItem(text, v)
        self.after = QComboBox()
        for v, text in AFTER_CHOICES:
            self.after.addItem(text, v)
        self.img_w = QSpinBox()
        self.img_w.setRange(*prefs_limits("image_workers"))
        self.vid_w = QSpinBox()
        self.vid_w.setRange(*prefs_limits("video_workers"))
        self.crf = QSpinBox()
        self.crf.setRange(*prefs_limits("compress_crf"))
        f.addRow(QLabel("General", objectName="sect"))
        f.addRow(self.hover)
        f.addRow(self.thumbs)
        row("notify", self.notify)
        row("after_convert", self.after)
        f.addRow(self.updates)
        f.addRow(QLabel("Video", objectName="sect"))
        f.addRow(self.precise)
        row("compress_crf", self.crf)
        f.addRow(QLabel("Speed", objectName="sect"))
        row("image_workers", self.img_w)
        row("video_workers", self.vid_w)
        h = QLabel("Speed changes apply right away when nothing is converting, otherwise after Restart.",
                   objectName="hint")
        h.setWordWrap(True)
        f.addRow(h)

        f.addRow(QLabel("Optional: document formats", objectName="sect"))
        self.pandoc_state = QLabel(objectName="hint")
        self.pandoc_state.setWordWrap(True)
        self.b_pandoc = QPushButton("Install document formats (Pandoc)…")
        self.b_pandoc.setToolTip("Adds Markdown, HTML, EPUB, ODT, RTF and DOCX conversions and PDF → DOCX. "
                                 "Asks first, then installs Pandoc with Windows Package Manager (winget).")
        self.b_pandoc.clicked.connect(self.install_pandoc)
        f.addRow(self.pandoc_state)
        f.addRow(self.b_pandoc)
        self._winget = None
        self._wtimer = QTimer(self, interval=1000)
        self._wtimer.timeout.connect(self._poll_winget)

        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.save)
        bb.rejected.connect(self.reject)
        f.addRow(bb)

    def _pandoc_text(self):
        import common
        p = common.find_exe("pandoc", refresh=True)
        if p:
            self.pandoc_state.setText("Pandoc is installed: document formats are available.")
            self.b_pandoc.setEnabled(False)
            self.b_pandoc.setText("Pandoc is installed")
        elif self._winget is not None:
            self.pandoc_state.setText("Installing Pandoc… (see the winget window)")
            self.b_pandoc.setEnabled(False)
        else:
            self.pandoc_state.setText("Pandoc is not installed. Images, video, audio, PDF and Office files work "
                                      "without it.")
            self.b_pandoc.setEnabled(True)

    def load(self):
        g = self.prefs.get
        self.hover.setChecked(g("hover_enabled"))
        self.thumbs.setChecked(g("thumbnails"))
        self.precise.setChecked(g("trim_precise"))
        self.updates.setChecked(g("update_check"))
        i = self.notify.findData(g("notify"))
        self.notify.setCurrentIndex(max(0, i))
        self.after.setCurrentIndex(max(0, self.after.findData(g("after_convert"))))
        self.img_w.setValue(g("image_workers"))
        self.vid_w.setValue(g("video_workers"))
        self.crf.setValue(g("compress_crf"))
        self._pandoc_text()

    def save(self):
        self.prefs.set_settings({"hover_enabled": self.hover.isChecked(), "thumbnails": self.thumbs.isChecked(),
                                 "trim_precise": self.precise.isChecked(), "notify": self.notify.currentData(),
                                 "after_convert": self.after.currentData(),
                                 "update_check": self.updates.isChecked(),
                                 "image_workers": self.img_w.value(), "video_workers": self.vid_w.value(),
                                 "compress_crf": self.crf.value()})
        self.on_saved()
        self.accept()

    # ---- optional Pandoc install (explicit consent; winget does the download, not Recaster) ----
    WINGET_ARGS = ["install", "--id", "JohnMacFarlane.Pandoc", "--exact", "--source", "winget", "--scope", "user",
                   "--accept-package-agreements", "--accept-source-agreements"]

    @staticmethod
    def winget_exe():
        p = os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WindowsApps", "winget.exe")
        return p if os.path.isfile(p) else None

    def install_pandoc(self):
        from PySide6.QtWidgets import QMessageBox
        import common, subprocess
        wg = self.winget_exe()
        if not wg:
            r = QMessageBox.question(self, "Install Pandoc",
                                     "Windows Package Manager (winget) was not found on this PC.\n\n"
                                     "Open the Pandoc download page in your browser instead?")
            if r == QMessageBox.Yes:
                common.open_url("https://pandoc.org/installing.html")
            return
        r = QMessageBox.question(
            self, "Install document formats (Pandoc)?",
            "This downloads and installs Pandoc, a free document converter (GPL-2.0-or-later, by John "
            "MacFarlane), from the official winget catalogue, for your Windows user only (about 35 MB, no admin "
            "rights).\n\nRecaster doesn't download it itself: Windows Package Manager does, in a "
            "window you can watch. You can uninstall Pandoc later from Settings > Apps.\n\nInstall Pandoc now?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if r != QMessageBox.Yes:
            return
        try:
            self._winget = subprocess.Popen([wg] + self.WINGET_ARGS, creationflags=0x00000010,  # CREATE_NEW_CONSOLE
                                            cwd=os.path.dirname(wg))
        except OSError:
            QMessageBox.warning(self, "Install Pandoc", "Could not start winget.")
            return
        self._wtimer.start()
        self._pandoc_text()

    def _poll_winget(self):
        if self._winget is None or self._winget.poll() is None:
            return
        self._wtimer.stop()
        self._winget = None
        self._pandoc_text()
        if self.on_pandoc:
            self.on_pandoc()


def prefs_limits(key):
    import prefs
    return prefs.LIMITS[key]
