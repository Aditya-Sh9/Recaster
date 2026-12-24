"""The small "What's new" / "new version is out" window. Created lazily, only when shown."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

import common
import ui
import updates
import welcome

UPDATE_TITLE = "Tell me when a new version is out"
UPDATE_HINT = "Looks at Recaster's website once a day. Nothing about you or your files is sent."

CSS = welcome.CSS + """
QScrollArea, QWidget#list { background: transparent; border: none; }
QScrollBar:vertical { background: transparent; width: 8px; margin: 0; }
QScrollBar::handle:vertical { background: #52525b; border-radius: 4px; min-height: 28px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QLabel#item { font: 13px 'Segoe UI'; color: #e4e4e7; }
QLabel#dot { font: 700 13px 'Segoe UI'; color: #4fc29b; }
"""


class News(QDialog):
    """`available`: newer versions to download. Otherwise: what changed in the version now running."""

    def __init__(self, app, versions, available):
        super().__init__()
        self.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        self.setObjectName("welcome")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setStyleSheet(CSS)
        self.setWindowIcon(ui.app_icon())
        newest = versions[0][0]
        title = f"Recaster {newest} is out" if available else f"What's new in Recaster {newest}"
        self.setWindowTitle(title)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(14)

        head = QHBoxLayout()
        head.setSpacing(14)
        icon = QLabel()
        icon.setPixmap(ui.draw_icon(96))
        icon.setFixedSize(48, 48)
        icon.setScaledContents(True)
        head.addWidget(icon, 0, Qt.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(2)
        col.addWidget(QLabel(title, objectName="h1"))
        sub = QLabel(f"You have {common.VERSION}. Here is what changed since then." if available
                     else "Recaster was updated. Here is what changed.", objectName="hint")
        col.addWidget(sub)
        head.addLayout(col, 1)
        root.addLayout(head)

        body = QWidget(objectName="list")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 8, 0)
        bl.setSpacing(8)
        for v, items in versions:
            if len(versions) > 1:
                bl.addWidget(QLabel(f"VERSION {v}", objectName="h2"))
            for text in items or ["See the download page for the full list."]:
                line = QHBoxLayout()
                line.setSpacing(8)
                line.addWidget(QLabel("•", objectName="dot"), 0, Qt.AlignTop)
                t = QLabel(objectName="item")
                t.setTextFormat(Qt.PlainText)  # release notes come from the internet: never as HTML
                t.setText(text)
                t.setWordWrap(True)
                line.addWidget(t, 1)
                bl.addLayout(line)
        bl.addStretch(1)
        card = QFrame(objectName="card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(16, 14, 8, 14)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setWidget(body)
        cl.addWidget(self.scroll)
        root.addWidget(card)

        self.sw = welcome.Switch(UPDATE_TITLE, UPDATE_HINT)
        self.sw.setChecked(app.prefs.get("update_check"))
        self.sw.toggled.connect(app.set_update_check)
        root.addWidget(self.sw)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        if available:
            btns.addWidget(QLabel("Opens the download page in your browser.", objectName="hint"))
        btns.addStretch(1)
        self.b_ok = QPushButton("Download" if available else "Got it", objectName="primary")
        if available:
            later = QPushButton("Later")
            later.clicked.connect(self.reject)
            btns.addWidget(later)
            self.b_ok.clicked.connect(lambda: common.open_url(updates.DOWNLOAD_URL))
        self.b_ok.clicked.connect(self.accept)
        self.b_ok.setDefault(True)
        btns.addWidget(self.b_ok)
        root.addLayout(btns)

        self.setFixedWidth(560)
        # as tall as the list needs, up to a point; then it scrolls
        self.scroll.setFixedHeight(min(320, body.heightForWidth(560 - 48 - 26) + 4))

    def present(self):
        self.adjustSize()
        scr = self.screen().availableGeometry()
        self.move(scr.center().x() - self.width() // 2, max(scr.top() + 20, scr.center().y() - self.height() // 2))
        self.show()
        self.raise_()
        self.activateWindow()
        self.b_ok.setFocus()
