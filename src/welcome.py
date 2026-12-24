"""First-run Welcome window (also: tray > Help / Welcome). Created lazily, only when shown.

Everything here is drawn with QPainter (no image files), uses the popup's palette, scales with the
monitor's DPI (Qt 6 is per-monitor DPI aware) and is fully keyboard operable:
Tab / Shift+Tab move, Space toggles a switch, Enter = "Got it", Esc closes.
"""
from PySide6.QtCore import Qt, QRectF, QPointF, QSize, Signal
from PySide6.QtGui import QPainter, QColor, QFont, QPen, QPainterPath, QLinearGradient, QIcon
from PySide6.QtWidgets import (QWidget, QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QCheckBox,
                               QFrame, QSizePolicy)

import common
import ui

ACCENT = "#f2f2f4"   # graphite: near-white accent on the dark welcome window
BG = "#111118"
CARD = "#1b1b24"
TEXT = "#f4f4f5"
MUTED = "#a1a1aa"

CSS = f"""
QDialog#welcome {{ background: {BG}; }}
QLabel {{ color: {TEXT}; font: 13px 'Segoe UI'; }}
QLabel#h1 {{ font: 700 24px 'Segoe UI'; color: white; }}
QLabel#lead {{ font: 14px 'Segoe UI'; color: #e4e4e7; }}
QLabel#ver {{ font: 600 11px 'Segoe UI'; color: #e4e4e7; background: rgba(255,255,255,0.16);
  border-radius: 9px; padding: 2px 9px; }}
QLabel#h2 {{ font: 700 12px 'Segoe UI'; color: #d4d4d8; letter-spacing: 1px; }}
QLabel#stepTitle {{ font: 700 15px 'Segoe UI'; color: white; }}
QLabel#stepText, QLabel#hint {{ font: 12px 'Segoe UI'; color: {MUTED}; }}
QLabel#tray {{ font: 12px 'Segoe UI'; color: #fde68a; background: rgba(251,191,36,0.10);
  border: 1px solid rgba(251,191,36,0.35); border-radius: 10px; padding: 9px 12px; }}
QFrame#card {{ background: {CARD}; border: 1px solid #2a2a36; border-radius: 14px; }}
QPushButton {{ color: {TEXT}; background: #262633; border: 1px solid #3a3a4a; border-radius: 9px;
  padding: 8px 14px; font: 600 12px 'Segoe UI'; }}
QPushButton:hover {{ background: #30304a; border-color: #f2f2f4; }}
QPushButton:focus {{ border: 2px solid #d4d4d8; }}
QPushButton#primary {{ color: #111114; background: {ACCENT}; border: 1px solid #ffffff; padding: 8px 22px; }}
QPushButton#primary:hover {{ background: #d4d4d8; }}
QPushButton#primary:focus {{ border: 2px solid #4fc29b; }}
"""


class Switch(QCheckBox):
    """A QCheckBox drawn as an on/off switch with a title and a hint line. Keyboard: Space toggles."""

    def __init__(self, title, hint, parent=None):
        super().__init__(title, parent)
        self.hint = hint
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(hint)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def sizeHint(self):
        return QSize(520, 50)

    def hitButton(self, pos):
        return self.rect().contains(pos)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        on = self.isChecked()
        tr = QRectF(2, (self.height() - 24) / 2, 44, 24)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1d7e60" if on else "#3f3f46"))
        p.drawRoundedRect(tr, 12, 12)
        p.setBrush(QColor("white"))
        kx = tr.right() - 21 if on else tr.left() + 3
        p.drawEllipse(QRectF(kx, tr.top() + 3, 18, 18))
        if self.hasFocus():
            p.setPen(QPen(QColor("#d4d4d8"), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(tr.adjusted(-3, -3, 3, 3), 15, 15)
        f = QFont("Segoe UI")
        f.setPixelSize(13)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(60, 4, self.width() - 60, 22), Qt.AlignLeft | Qt.AlignVCenter, self.text())
        f.setBold(False)
        f.setPixelSize(12)
        p.setFont(f)
        p.setPen(QColor(MUTED))
        p.drawText(QRectF(60, 25, self.width() - 60, 22), Qt.AlignLeft | Qt.AlignVCenter, self.hint)
        p.end()


class Art(QWidget):
    """Vector illustration for one step (drawn, scales with DPI)."""

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        self.setFixedSize(196, 112)
        self.setAccessibleName({1: "Illustration: holding Shift over a file",
                                2: "Illustration: the Recaster popup with format buttons",
                                3: "Illustration: the converted file next to the original"}[kind])

    @staticmethod
    def _font(p, px, bold=False):
        f = QFont("Segoe UI")
        f.setPixelSize(px)
        f.setBold(bold)
        p.setFont(f)

    def _file(self, p, x, y, color, label, w=34, h=42):
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x + w - 10, y)
        path.lineTo(x + w, y + 10)
        path.lineTo(x + w, y + h)
        path.lineTo(x, y + h)
        path.closeSubpath()
        c = QColor(color)
        bg = QColor(c)
        bg.setAlpha(50)
        p.setPen(QPen(c, 1.4))
        p.setBrush(bg)
        p.drawPath(path)
        p.setPen(c)
        self._font(p, 9, True)
        p.drawText(QRectF(x, y + h - 18, w, 14), Qt.AlignCenter, label)

    def _cursor(self, p, x, y):
        path = QPainterPath()
        path.moveTo(x, y)
        path.lineTo(x, y + 20)
        path.lineTo(x + 5, y + 15)
        path.lineTo(x + 9, y + 23)
        path.lineTo(x + 12, y + 21)
        path.lineTo(x + 8, y + 14)
        path.lineTo(x + 14, y + 14)
        path.closeSubpath()
        p.setPen(QPen(QColor("#111118"), 1.2))
        p.setBrush(QColor("white"))
        p.drawPath(path)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        # explorer-ish window
        p.setPen(QPen(QColor("#33334a"), 1))
        p.setBrush(QColor("#151520"))
        p.drawRoundedRect(QRectF(1, 1, 194, 110), 10, 10)
        p.setBrush(QColor("#23233a"))
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(1, 1, 194, 18), 10, 10)
        p.drawRect(QRectF(1, 10, 194, 9))
        for i, c in enumerate(("#f87171", "#fbbf24", "#4ade80")):
            p.setBrush(QColor(c))
            p.drawEllipse(QRectF(9 + i * 10, 6, 6, 6))
        k = self.kind
        if k == 1:
            self._file(p, 14, 32, ui.CAT_COLORS["video"], "MP4")
            self._file(p, 58, 32, ui.CAT_COLORS["image"], "PNG")
            self._file(p, 102, 32, ui.CAT_COLORS["pdf"], "PDF")
            p.setPen(QPen(QColor(ACCENT), 2))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(53, 28, 44, 50), 6, 6)
            self._cursor(p, 84, 58)
            # Shift keycap
            p.setPen(QPen(QColor("#d4d4d8"), 1.5))
            p.setBrush(QColor("#2a2a30"))
            p.drawRoundedRect(QRectF(130, 72, 58, 30), 7, 7)
            p.setPen(QColor("white"))
            self._font(p, 12, True)
            p.drawText(QRectF(130, 72, 58, 30), Qt.AlignCenter, "⇧ Shift")
        elif k == 2:
            self._file(p, 14, 32, ui.CAT_COLORS["image"], "PNG")
            self._cursor(p, 36, 62)
            pop = QRectF(58, 28, 130, 76)
            p.setPen(QPen(QColor(255, 255, 255, 40), 1))
            p.setBrush(QColor(24, 24, 27, 250))
            p.drawRoundedRect(pop, 10, 10)
            p.setPen(QColor("#71717a"))
            self._font(p, 7, True)
            p.drawText(QRectF(66, 32, 110, 12), Qt.AlignLeft | Qt.AlignVCenter, "CONVERT TO")
            chips = [("JPG", "image"), ("WEBP", "image"), ("PDF", "pdf"), ("GIF", "image"), ("ICO", "image")]
            for i, (t, cat) in enumerate(chips):
                cx = 66 + (i % 3) * 39
                cy = 48 + (i // 3) * 24
                c = QColor(ui.CAT_COLORS[cat])
                hl = i == 0
                bg = QColor(ACCENT) if hl else QColor(c.red(), c.green(), c.blue(), 30)
                p.setPen(QPen(QColor("#ffffff") if hl else QColor(c.red(), c.green(), c.blue(), 110), 1))
                p.setBrush(bg)
                p.drawRoundedRect(QRectF(cx, cy, 35, 18), 5, 5)
                p.setPen(QColor("#111114") if hl else c)
                self._font(p, 8, True)
                p.drawText(QRectF(cx, cy, 35, 18), Qt.AlignCenter, t)
            self._cursor(p, 84, 60)
        else:
            self._file(p, 22, 34, ui.CAT_COLORS["image"], "PNG")
            self._file(p, 84, 34, ui.CAT_COLORS["image"], "JPG")
            p.setPen(QPen(QColor("#d4d4d8"), 2))
            p.drawLine(QPointF(62, 55), QPointF(78, 55))
            p.drawLine(QPointF(73, 50), QPointF(78, 55))
            p.drawLine(QPointF(73, 60), QPointF(78, 55))
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#4ade80"))
            p.drawEllipse(QRectF(108, 26, 22, 22))
            p.setPen(QPen(QColor("#0b2e17"), 2.4))
            p.drawLine(QPointF(113, 37), QPointF(117.5, 41.5))
            p.drawLine(QPointF(117.5, 41.5), QPointF(125, 32))
            p.setPen(QColor(MUTED))
            self._font(p, 9)
            p.drawText(QRectF(10, 84, 176, 16), Qt.AlignCenter, "photo.png  →  photo.jpg (same folder)")
        p.end()


class Hero(QWidget):
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), self.height())
        g.setColorAt(0, QColor("#2e2e36"))
        g.setColorAt(1, QColor("#1f1f26"))
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 16, 16)
        p.fillPath(path, g)
        p.setClipPath(path)
        p.setPen(Qt.NoPen)
        for (x, y, r, a) in ((0.86, 0.15, 70, 30), (0.95, 0.9, 50, 22), (0.72, 1.05, 40, 18)):
            p.setBrush(QColor(255, 255, 255, a))
            p.drawEllipse(QPointF(self.width() * x, self.height() * y), r, r)
        p.end()


class Welcome(QDialog):
    """Non-modal dialog: Esc closes, Enter activates the focused button (\"Got it\" by default)."""
    closed = Signal()

    def __init__(self, app):
        super().__init__()
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.app = app
        self.setObjectName("welcome")
        self.setWindowTitle("Welcome to Recaster")
        self.setWindowIcon(ui.app_icon())
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(CSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 22, 22, 18)
        root.setSpacing(14)

        hero = Hero()
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(22, 18, 22, 18)
        hl.setSpacing(16)
        icon = QLabel()
        icon.setPixmap(ui.draw_icon(128))
        icon.setFixedSize(64, 64)
        icon.setScaledContents(True)
        icon.setAccessibleName("Recaster icon")
        hl.addWidget(icon, 0, Qt.AlignTop)
        tc = QVBoxLayout()
        tc.setSpacing(4)
        top = QHBoxLayout()
        h1 = QLabel("Welcome to Recaster", objectName="h1")
        top.addWidget(h1)
        top.addWidget(QLabel("v" + common.VERSION, objectName="ver"), 0, Qt.AlignVCenter)
        top.addStretch(1)
        tc.addLayout(top)
        lead = QLabel("Convert any file in two clicks: hold <b>Shift</b> over it in File Explorer and pick a "
                      "format. Everything happens on this PC: 100% offline conversions, no account, nothing uploaded.",
                      objectName="lead")
        lead.setWordWrap(True)
        tc.addWidget(lead)
        hl.addLayout(tc, 1)
        root.addWidget(hero)

        root.addWidget(QLabel("HOW TO USE IT", objectName="h2"))
        self.arts = []
        steps = QHBoxLayout()
        steps.setSpacing(12)
        for n, title, text in (
                (1, "Hold Shift over a file", "In File Explorer or on the Desktop, point at a file and hold "
                                              "the Shift key."),
                (2, "Pick a format", "A small popup shows what the file can become. Click one (or an "
                                     "action like Trim or Compress)."),
                (3, "Done", "The new file appears next to the original, with a new name. Your original is "
                            "never changed.")):
            card = QFrame(objectName="card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(12, 12, 12, 14)
            cl.setSpacing(8)
            self.arts.append(Art(n))
            cl.addWidget(self.arts[-1], 0, Qt.AlignHCenter)
            t = QLabel(f"{n}. {title}", objectName="stepTitle")
            cl.addWidget(t)
            d = QLabel(text, objectName="stepText")
            d.setWordWrap(True)
            cl.addWidget(d)
            cl.addStretch(1)
            card.setAccessibleName(f"Step {n}: {title}. {text}")
            steps.addWidget(card, 1)
        root.addLayout(steps)

        root.addWidget(QLabel("YOUR CHOICES (CHANGE THEM ANY TIME FROM THE TRAY ICON)", objectName="h2"))
        self.sw_auto = Switch("Start Recaster when I sign in to Windows",
                              "Recommended, so the Shift popup always works. Uses only your user's Startup list.")
        self.sw_menu = Switch("Add \"Convert to…\" to the right-click menu",
                              "Optional. On Windows 11 it is under \"Show more options\".")
        self.sw_upd = Switch("Tell me when a new version is out",
                             "Optional. Looks at Recaster's website once a day. Nothing about you or your files is sent.")
        switches = QVBoxLayout()
        switches.setSpacing(2)
        for w in (self.sw_auto, self.sw_menu, self.sw_upd):
            switches.addWidget(w)
        root.addLayout(switches)
        self.sw_auto.toggled.connect(self._auto)
        self.sw_menu.toggled.connect(self._menu)
        self.sw_upd.toggled.connect(self._updates)

        tray = QLabel("Where is it? Recaster runs quietly in the <b>system tray</b>, bottom-right next to "
                      "the clock. If you don't see its icon (a green arrow), click the <b>^</b> arrow there. You can drag "
                      "the icon onto the taskbar to keep it visible.", objectName="tray")
        tray.setWordWrap(True)
        root.addWidget(tray)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.b_friendly = QPushButton("Open the friendly guide (PDF)")
        self.b_tech = QPushButton("Open the technical guide (PDF)")
        self.b_settings = QPushButton("Open settings")
        self.b_ok = QPushButton("Got it", objectName="primary")
        self.b_friendly.clicked.connect(lambda: self._doc("friendly"))
        self.b_tech.clicked.connect(lambda: self._doc("technical"))
        self.b_settings.clicked.connect(self.app.open_settings)
        self.b_ok.clicked.connect(self.accept)
        for b in (self.b_friendly, self.b_tech, self.b_settings):
            b.setCursor(Qt.PointingHandCursor)
            btns.addWidget(b)
        btns.addStretch(1)
        self.b_ok.setCursor(Qt.PointingHandCursor)
        self.b_ok.setDefault(True)
        btns.addWidget(self.b_ok)
        root.addLayout(btns)
        self.note = QLabel("", objectName="hint")
        self.note.hide()
        root.addWidget(self.note)
        for w in (self.sw_auto, self.sw_menu, self.sw_upd, self.b_friendly, self.b_tech, self.b_settings, self.b_ok):
            w.setFocusPolicy(Qt.StrongFocus)
        self.finished.connect(lambda _r: self.closed.emit())
        self.setFixedWidth(760)
        self._loading = False

    def refresh(self):
        import shellmenu
        self._loading = True
        self.sw_auto.setChecked(common.autostart_value() is not None)
        self.sw_menu.setChecked(shellmenu.installed())
        self.sw_upd.setChecked(self.app.prefs.get("update_check"))
        self._loading = False
        self.note.hide()

    def _auto(self, on):
        if not self._loading:
            self.app.set_autostart(on)

    def _menu(self, on):
        if not self._loading:
            self.app.set_shellmenu(on)

    def _updates(self, on):
        if not self._loading:
            self.app.set_update_check(on)

    def _doc(self, which):
        if not common.open_doc(which):
            self.note.setText("The guide files were not found next to the app. They are also in the docs folder "
                              "of the GitHub project.")
            self.note.show()
            self.fit()

    def fit(self):
        """Exactly as tall as the content needs (adjustSize would squash it to 2/3 of the screen); on a
        small screen the drawings give way first."""
        room = self.screen().availableGeometry().height() - 40  # title bar
        for a in self.arts:
            a.show()
        if self.layout().totalHeightForWidth(self.width()) > room:
            for a in self.arts:
                a.hide()
        self.layout().activate()
        self.resize(self.width(), self.layout().totalHeightForWidth(self.width()))

    def present(self):
        self.refresh()
        self.fit()
        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, max(scr.top() + 20, scr.center().y() - self.height() // 2))
        self.show()
        self.raise_()
        self.activateWindow()
        self.b_ok.setFocus()

