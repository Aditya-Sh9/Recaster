"""Tray app (Qt): popup, hover polling, jobs, right-click IPC jobs, tray menu."""
import os, sys, time, ctypes, subprocess, threading
from ctypes import wintypes

import common
from common import log, short
from app import valid_msg, MAX_BATCH

user32 = ctypes.windll.user32

# ---------------- the tray app ----------------
from PySide6.QtCore import Qt, QTimer, Signal, QObject, QUrl, QMimeData
from PySide6.QtGui import QCursor, QIcon, QAction
from PySide6.QtWidgets import QApplication, QSystemTrayIcon, QMenu

VK_SHIFT, VK_ESCAPE = 0x10, 0x1B
HOLD_S = 0.20      # Shift must be HELD this long before the popup may appear (a tap does nothing)
MOVE_PX = 3        # re-run the file lookup when the cursor moves this far while Shift is held


class Bridge(QObject):
    hovered = Signal(str, int, int, object, float, object)
    progress = Signal(object)
    done = Signal(object)
    ipc_msg = Signal(object)
    duration = Signal(str, float)
    info = Signal(str, object)
    sha = Signal(str, str)
    update = Signal(object)


class App:
    def __init__(self, initial=(), welcome=False):
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Recaster")
        except Exception:
            pass
        self.qa = QApplication(sys.argv[:1])
        self.qa.setQuitOnLastWindowClosed(False)
        self.br = Bridge()
        self.br.ipc_msg.connect(self.on_ipc)
        import ipc
        self.server = ipc.Server(self.br.ipc_msg.emit)  # up early so parallel right-click launches find us

        import engine, jobs, locate, prefs, ui
        self.engine, self.ui = engine, ui
        self.prefs = prefs.Prefs()
        self.jobs = jobs.JobManager(self.br.progress.emit, self.br.done.emit, self.workers)
        self.br.hovered.connect(self.on_hover)
        self.br.progress.connect(self.on_progress)
        self.br.done.connect(self.on_done)
        self.br.duration.connect(self.on_duration)
        self.br.info.connect(self.on_info)
        self.br.sha.connect(self.on_sha)
        self.br.update.connect(self.on_update)

        self.popup = ui.Popup()
        self.popup.pick.connect(self.on_pick)
        self.popup.info_wanted.connect(self.read_info)
        self.popup.sha_wanted.connect(self.copy_sha)
        import hotkeys
        self.keys = hotkeys.HotKeys(self.popup.pick_index)
        self.qa.installNativeEventFilter(self.keys)
        self.popup.active.connect(self.keys.set)
        self.popup.inactive.connect(self.keys.clear)
        self.popup.cancel_clicked.connect(self.on_cancel)
        self.popup.reveal.connect(lambda: self.reveal(self.popup.reveal_path))
        self.popup.open_file.connect(lambda: self.open_output(self.popup.reveal_path))
        self.trim = None
        self.ask = None
        self.settings_dlg = None
        self.welcome = None  # created lazily (welcome.py is only imported when shown)
        self.news = None     # "What's new" window (news.py is only imported when shown)
        self.newer = []      # newer versions found by the optional update check
        self.checking = False
        self.thumbs = ui.Thumbs()
        self.thumbs.ready.connect(self.popup.set_thumb)

        self.files = []
        self.current = None
        self.shift_down = False
        self.shift_since = 0.0
        self.armed = False         # Shift has been held >= HOLD_S
        self.zone = None           # physical-px rect (l,t,r,b) of the hovered file; leaving it hides the popup
        self.last_req = (-9999, -9999)
        self.shown_at = 0.0
        self.last_reveal = None
        self.done_fg = 0           # foreground window when the done card appeared
        self.pending = {}          # target -> [paths] from right-click invocations (collected into one batch)
        self.pending_t0 = 0.0
        self.collect = QTimer(singleShot=True, interval=600)
        self.collect.timeout.connect(self.flush_pending)

        self.worker = locate.LookupWorker(self.on_lookup)
        self.worker.submit(None, None)  # build COM/UIA objects now so the first Shift is instant
        self.t = QTimer(interval=16)
        self.t.setTimerType(Qt.PreciseTimer)
        self.t.timeout.connect(self.poll)
        self.t.start()
        self.make_tray()
        threading.Thread(target=self.warm, daemon=True, name="warm").start()
        for m in initial:
            self.on_ipc(m)
        if welcome or not common.read_state().get("welcomed"):
            QTimer.singleShot(400, lambda: self.show_welcome(first=True))
        elif not initial:
            QTimer.singleShot(400, self.show_whats_new)
        self.update_t = QTimer(interval=3600 * 1000)  # hourly look at the clock; updates.due() allows one check a day
        self.update_t.timeout.connect(self.check_updates)
        self.update_t.start()
        QTimer.singleShot(15000, self.check_updates)

    def workers(self):
        g = self.prefs.get
        return {"light": g("image_workers"), "media": g("video_workers"), "office": 1}

    def warm(self):
        try:
            if common.repair_autostart():
                log.error("autostart pointed at a missing exe; repaired")  # rare; worth one log line
            self.engine.has_nvenc()
            import shellmenu
            if shellmenu.installed() and not shellmenu.up_to_date():
                shellmenu.install()  # exe moved / switched between script and frozen build
        except Exception:
            log.error("warm-up failed", exc_info=True)

    # ---------------- tray ----------------
    def make_tray(self):
        import shellmenu
        self.icon = self.ui.app_icon()
        self.tray = QSystemTrayIcon(self.icon)
        self.tray.messageClicked.connect(lambda: self.toast_action())
        m = QMenu()
        m.setStyleSheet(self.ui.CSS)
        self.a_status = QAction("Idle", m, enabled=False)
        self.a_update = QAction("", m, visible=False)
        self.a_update.triggered.connect(self.show_update)
        self.a_menu = QAction("Right-click menu (Convert to…)", m, checkable=True, checked=shellmenu.installed())
        self.a_menu.toggled.connect(self.set_shellmenu)
        self.a_pause = QAction("Pause the Shift popup", m, checkable=True,
                               checked=not self.prefs.get("hover_enabled"))
        self.a_pause.toggled.connect(self.set_paused)
        self.a_auto = QAction("Start with Windows", m, checkable=True, checked=self.autostart_on())
        self.a_auto.toggled.connect(self.set_autostart)
        a_set = QAction("Settings…", m)
        a_set.triggered.connect(self.open_settings)
        a_welcome = QAction("Help / Welcome…", m)
        a_welcome.triggered.connect(lambda: self.show_welcome(first=False))
        hm = QMenu("Guides && about", m)
        hm.setStyleSheet(self.ui.CSS)
        for text, fn in (("Friendly guide (PDF)", lambda: self.open_doc("friendly")),
                         ("Technical guide (PDF)", lambda: self.open_doc("technical")),
                         ("About / licences…", self.show_about),
                         ("Check for updates (opens GitHub in your browser)",
                          lambda: common.open_url(common.RELEASES_URL))):
            a = hm.addAction(text)
            a.triggered.connect(fn)
        a_log = QAction("Open log folder", m)
        a_log.triggered.connect(lambda: subprocess.Popen([common.system_exe("explorer.exe"), common.APPDIR]))
        a_rs = QAction("Restart", m)
        a_rs.triggered.connect(self.restart)
        a_q = QAction("Quit", m)
        a_q.triggered.connect(self.quit)
        for a in (self.a_status, self.a_update, None, self.a_pause, self.a_menu, self.a_auto, a_set, None, a_welcome, hm, a_log,
                  None, a_rs, a_q):
            if a is None:
                m.addSeparator()
            elif isinstance(a, QMenu):
                m.addMenu(a)
            else:
                m.addAction(a)
        m.aboutToShow.connect(self.sync_menu)
        self.help_menu = hm
        self.menu = m
        self.tray.setContextMenu(m)
        self.update_status()
        self.tray.show()

    def toast(self, title, text, ms, action=None):
        """A Windows notification; clicking it runs `action` (default: show the last converted file)."""
        self.toast_action = action or (lambda: self.reveal(self.last_reveal))
        self.tray.showMessage(title, text, self.icon, ms)

    def sync_menu(self):
        """Reflect changes made elsewhere (Welcome window, Settings, installer) before the menu opens."""
        import shellmenu
        for a, v in ((self.a_auto, self.autostart_on()), (self.a_menu, shellmenu.installed()),
                     (self.a_pause, not self.prefs.get("hover_enabled"))):
            if a.isChecked() != v:
                a.blockSignals(True)
                a.setChecked(v)
                a.blockSignals(False)

    def set_paused(self, paused):
        self.prefs.set_settings({"hover_enabled": not paused})
        self.update_status()

    def update_status(self):
        n = self.jobs.active_jobs()
        idle = "Idle - hold Shift over a file" if self.prefs.get("hover_enabled") else "Paused (tray > Pause)"
        text = f"Converting {n} job{'s' if n != 1 else ''}…" if n else idle
        self.a_status.setText(text)
        self.tray.setToolTip("Recaster - " + text)

    def set_shellmenu(self, on):
        import shellmenu
        try:
            shellmenu.install() if on else shellmenu.uninstall()
        except Exception:
            log.error("right-click menu update failed", exc_info=True)
            self.toast("Recaster", "Could not update the right-click menu", 4000)

    @staticmethod
    def autostart_on():
        return common.autostart_value() is not None

    def set_autostart(self, on):
        try:
            common.set_autostart(on)
        except OSError:
            log.error("autostart update failed", exc_info=True)
            self.toast("Recaster", "Could not change 'Start with Windows'", 4000)

    # ---------------- new versions (optional, off by default) ----------------
    def set_update_check(self, on):
        self.prefs.set_settings({"update_check": bool(on)})
        self.check_updates()

    def check_updates(self):
        """Hourly, and when the switch changes. Nothing is requested unless the user turned it on."""
        import updates
        on, saved = self.prefs.get("update_check"), common.read_state().get("update")
        self.set_newer(updates.remembered(saved) if on else [])
        if not self.checking and updates.due(on, saved, time.time()):
            self.checking = True
            threading.Thread(target=lambda: self.br.update.emit(updates.fetch()), daemon=True, name="updates").start()

    def on_update(self, found):
        self.checking = False
        if found is None or not self.prefs.get("update_check"):  # failed, or switched off meanwhile
            return
        common.write_state(update={"at": time.time(), "news": dict(found)})
        self.set_newer(found)
        if found and common.read_state().get("update_told") != found[0][0]:  # one notification per version
            common.write_state(update_told=found[0][0])
            if self.prefs.get("notify") != "never":
                self.toast(f"Recaster {found[0][0]} is out", "Click to see what's new.", 9000, self.show_update)

    def set_newer(self, found):
        self.newer = found
        if found:
            self.a_update.setText(f"Recaster {found[0][0]} is out: see what's new…")
        self.a_update.setVisible(bool(found))

    def show_update(self):
        if self.newer:
            self.open_news(self.newer, True)

    def show_whats_new(self):
        """Once after an update. The list ships with the app, so this needs no internet."""
        import updates
        s = common.read_state()
        if updates.is_newer(common.VERSION, s.get("news") or s.get("welcomed")) and common.VERSION in updates.WHATS_NEW:
            self.open_news([(common.VERSION, updates.WHATS_NEW[common.VERSION])], False)
        if s.get("news") != common.VERSION:
            common.write_state(news=common.VERSION)

    def open_news(self, versions, available):
        import news
        if self.news is not None:
            self.news.close()
        self.news = w = news.News(self, versions, available)
        w.destroyed.connect(lambda: setattr(self, "news", None) if self.news is w else None)
        w.present()

    # ---------------- help ----------------
    def show_welcome(self, first=False):
        if self.welcome is None:
            import welcome
            self.welcome = welcome.Welcome(self)
            self.welcome.closed.connect(self.welcome_closed)
        if first and common.is_portable() and not common.read_state().get("welcomed") and not self.autostart_on():
            self.set_autostart(True)  # portable first run: default ON, shown (and switchable) in the window
        self.welcome.present()

    def welcome_closed(self):
        first = not common.read_state().get("welcomed")
        common.write_state(welcomed=common.VERSION, news=common.VERSION)
        self.sync_menu()
        if first:
            self.toast("Recaster is running",
                       "Hold Shift over a file to convert it. Recaster lives in the tray: click the ^ "
                       "arrow next to the clock (bottom-right) and look for the icon with the green arrow.",
                       9000)

    def open_doc(self, which):
        if not common.open_doc(which):
            self.toast("Recaster", "The guide was not found next to the app.", 4000)

    def show_about(self):
        from PySide6.QtWidgets import QMessageBox
        notices = os.path.join(common.root_dir(), "THIRD_PARTY_NOTICES.md")
        box = QMessageBox()
        box.setWindowTitle("About Recaster")
        box.setWindowIcon(self.icon)
        box.setIconPixmap(self.ui.draw_icon(64))
        box.setTextFormat(Qt.RichText)
        box.setText(f"<b>Recaster {common.VERSION}</b><br>Hold Shift over a file in Explorer to convert it."
                    f"<br><br>{common.COPYRIGHT}<br>Licensed under the {common.LICENSE_NAME} licence."
                    "<br><br>100% offline conversions. No telemetry, no accounts. Recaster only goes online to look "
                    "for a new version, and only if you turn that on.")
        box.setInformativeText("Bundled components keep their own licences (Qt/PySide6 LGPL-3.0, FFmpeg GPL-3.0, "
                               "Pillow, pypdfium2, pywin32 and others): see THIRD_PARTY_NOTICES.md.")
        b_lic = box.addButton("Open licences", QMessageBox.ActionRole)
        b_web = box.addButton("Project page", QMessageBox.ActionRole)
        box.addButton(QMessageBox.Close)
        box.exec()
        if box.clickedButton() is b_lic and os.path.isfile(notices):
            try:
                os.startfile(notices)
            except OSError:
                subprocess.Popen([common.system_exe("notepad.exe"), notices])
        elif box.clickedButton() is b_web:
            common.open_url(common.REPO_URL)

    def open_settings(self):
        if self.settings_dlg is None:
            self.settings_dlg = self.ui.SettingsDialog(self.prefs, self.settings_saved, self.pandoc_changed)
        self.settings_dlg.load()
        self.settings_dlg.show()
        self.settings_dlg.raise_()
        self.settings_dlg.activateWindow()

    def settings_saved(self):
        self.jobs.resize_pools()  # takes effect now if idle, otherwise on next restart
        self.sync_menu()
        self.update_status()

    def pandoc_changed(self):
        """Pandoc was just installed from Settings: new document targets appear in the popup at once;
        refresh the right-click menu too if it is on."""
        import shellmenu
        common.find_exe("pandoc", refresh=True)
        if shellmenu.installed():
            threading.Thread(target=shellmenu.install, daemon=True, name="shellmenu").start()

    def restart(self):
        try:
            subprocess.Popen(common.launcher() + ["--wait-pid", str(os.getpid())], close_fds=True,
                             cwd=common.APPDIR, creationflags=0x00000008 | 0x00000200)  # DETACHED | NEW_GROUP
        except Exception:
            log.error("restart failed", exc_info=True)
            return
        self.quit()

    def quit(self):
        self.t.stop()
        self.server.stop()
        self.jobs.shutdown()  # cancels running jobs: kills our ffmpeg/Office, partial outputs removed
        self.tray.hide()
        self.qa.quit()

    @staticmethod
    def reveal(path):
        if path and os.path.isdir(path):   # a folder of pages: open it
            subprocess.Popen([common.system_exe("explorer.exe"), os.path.normpath(path)])
        elif path and os.path.exists(path):
            subprocess.Popen([common.system_exe("explorer.exe"), "/select,", os.path.normpath(path)])

    # Never launch anything but a file of ours: a regular file whose extension is one of our output formats.
    _NEVER_OPEN = {"exe", "com", "bat", "cmd", "ps1", "vbs", "vbe", "js", "jse", "wsf", "msi", "msc", "scr", "hta",
                   "lnk", "url", "dll", "reg", "cpl", "jar", "html", "htm", "svg", "ts"}

    def openable_ext(self, ext):
        e = self.engine
        ok = e.VIDEO | e.AUDIO | e.IMAGE | e.DOC_WORD | e.DOC_PPT | e.DOC_XLS | set(e.PANDOC_OUT) | {"pdf", "txt", "csv"}
        return ext in ok and ext not in self._NEVER_OPEN

    def open_output(self, path):
        try:
            ext = os.path.splitext(path or "")[1].lower().lstrip(".")
            if path and self.openable_ext(ext) and os.path.isfile(path) and not os.path.islink(path):
                os.startfile(os.path.normpath(path))
            else:
                log.error("refused to open output (ext=%s)", ext)
        except Exception:
            log.error("open output failed", exc_info=True)
        self.popup.dismiss()

    # ---------------- input polling (25 ms, cheap: two GetAsyncKeyState calls) ----------------
    @staticmethod
    def phys_cursor():
        raw = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(raw))
        return raw.x, raw.y

    def over_popup(self, margin=6):
        return self.popup.isVisible() and self.popup.geometry().adjusted(-margin, -margin, margin, margin).contains(QCursor.pos())

    def popup_rect_phys(self):
        """Visible panel of the popup in physical px (window rect minus its transparent shadow margin)."""
        r = wintypes.RECT()
        if not user32.GetWindowRect(int(self.popup.winId()), ctypes.byref(r)):
            return None
        m = max(0, int(round(self.ui.SHADOW * self.popup.devicePixelRatioF())) - 3)
        return r.left + m, r.top + m, r.right - m, r.bottom - m

    @staticmethod
    def _in(rect, x, y):
        return rect is not None and rect[0] <= x < rect[2] and rect[1] <= y < rect[3]

    def poll(self):
        down = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
        esc = bool(user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001)
        now = time.time()
        p = self.popup
        if down and not self.shift_down:
            self.shift_since = now
        self.shift_down = down
        was_armed = self.armed
        self.armed = down and now - self.shift_since >= HOLD_S
        if not down:
            self.last_req = (-9999, -9999)
        picking = p.isVisible() and p.state == "pick" and not p.busy and not p.menu_open
        x, y = self.phys_cursor()
        in_pop = picking and self._in(self.popup_rect_phys(), x, y)
        in_zone = self._in(self.zone, x, y)

        # 1) ask which file is under the cursor (only while Shift is HELD, never on the press itself)
        asking = (self.trim and self.trim.isVisible()) or (self.ask and self.ask.isVisible())
        hover_ok = self.prefs.settings["hover_enabled"] and not asking
        if self.armed and hover_ok and not p.busy and not p.menu_open and not in_pop and not (picking and in_zone):
            lx, ly = self.last_req
            if not was_armed or abs(x - lx) + abs(y - ly) >= MOVE_PX:
                self.last_req = (x, y)
                self.worker.submit(x, y, now)

        # 2) hide rules for the pick popup: instant, no timers
        if not p.isVisible() or p.menu_open or p.fading:
            return
        if p.state == "done":          # the done card is a notification: switching windows dismisses it
            fg = user32.GetForegroundWindow()
            if fg and self.done_fg and fg != self.done_fg:
                log.debug("hide done (window switched)")
                p.dismiss()
                return
        if p.busy:
            if esc:
                log.debug("hide esc (job continues)")
                p.hide()
            return
        if p.hide_timer.isActive():
            if esc:
                p.hide()
            return
        if esc and now - self.shown_at > 0.05:
            log.debug("hide esc")
            p.dismiss()
            return
        if in_pop:
            return                      # engaged: you can release Shift and click
        if not (down and in_zone):      # left the file (and not heading into the popup), or Shift released
            log.debug("hide %s", "shift released" if not down else "left file")
            p.dismiss()

    def on_lookup(self, x, y, tag, path, info):  # lookup worker thread
        if common.DEBUG:
            log.debug("lookup (%d,%d) ms=%s %s %s %r -> %s sel=%s", x, y, info.get("ms", info.get("uia_ms")),
                      info.get("root"), info.get("how"), info.get("name"), path, len(info.get("sel") or ()))
        if path:
            self.br.hovered.emit(path, x, y, info.get("sel"), info.get("t_done", 0.0), info.get("rect"))

    def _common(self, files):
        e = self.engine
        exts = [os.path.splitext(f)[1].lower().lstrip(".") for f in files]
        tsets = [e.targets_for(x) for x in exts]
        asets = [e.actions_for(x) for x in exts]
        base_t, base_a = tsets[0], asets[0]
        targets = [t for t in base_t if all(t in s for s in tsets[1:])]
        actions = [a for a in base_a if all(a in s for s in asets[1:])]
        return targets, actions

    def on_hover(self, path, x, y, sel, t_done, rect=None):
        cx, cy = self.phys_cursor()
        if abs(cx - x) + abs(cy - y) > 60 or not self.armed:
            log.debug("stale hover dropped")
            return
        if self.popup.busy or self.popup.menu_open:
            return
        e = self.engine
        ext = os.path.splitext(path)[1].lower().lstrip(".")
        files = [path]
        if sel:
            conv = [f for f in sel if e.targets_for(os.path.splitext(f)[1]) or e.actions_for(os.path.splitext(f)[1])]
            if len(conv) > 1:
                t, a = self._common(conv)
                if t or a:
                    files = conv[:MAX_BATCH]
        if len(files) > 1:
            targets, actions = self._common(files)
        else:
            targets, actions = e.targets_for(ext), e.actions_for(ext)
        if not targets and not actions:
            log.debug("no targets for %s", short(path))
            return
        key = (path, len(files))
        self.zone = tuple(rect) if rect else None
        if self.popup.isVisible() and self.popup.state == "pick" and self.current == key:
            return  # already showing this; don't jump away from the cursor
        self.current, self.files = key, files
        targets = self.prefs.order(ext, targets)
        actions = self.prefs.order(ext, actions)
        size = ""
        if len(files) == 1:
            try:
                size = self.ui._human(os.stat(path).st_size)
            except OSError:
                pass
        lc = QCursor.pos()
        anchor = None
        if self.zone:
            dpr = (QApplication.screenAt(lc) or QApplication.primaryScreen()).devicePixelRatio() or 1.0
            anchor = (lc.y() + (self.zone[1] - cy) / dpr, lc.y() + (self.zone[3] - cy) / dpr)  # file top/bottom, logical px
        import extras
        top = self.prefs.top(ext, targets + actions, extras.top_defaults(ext, targets))
        self.popup.show_for(path, files, targets, actions, lc, size, anchor, top)
        self.shown_at = time.time()
        if len(files) == 1 and self.prefs.get("thumbnails"):
            self.thumbs.request(path)  # images only; async; never for video
        if common.DEBUG:
            log.debug("shown n=%d in %.1f ms after lookup", len(files), (time.perf_counter() - t_done) * 1000 if t_done else -1)
            QTimer.singleShot(200, self.log_popup_state)

    def log_popup_state(self):
        p = self.popup
        h = int(p.winId())
        r = wintypes.RECT()
        user32.GetWindowRect(h, ctypes.byref(r))
        ex = user32.GetWindowLongW(h, -20)
        chips = []
        for b in p.chips + list(p.tab_btns.values()) + [p.btn_cancel, p.btn_show]:
            if b.isVisible():
                g = b.rect().center()
                c = b.mapToGlobal(g)
                chips.append("%s@%d,%d" % (b.property("t") or getattr(b, "key", None) or b.text().split()[-1].lower(), c.x(), c.y()))
        log.debug("popup state=%s visible=%s win32visible=%s opacity=%.2f topmost=%s rect=(%d,%d,%d,%d) dpr=%.2f chips=%s",
                  p.state, p.isVisible(), bool(user32.IsWindowVisible(h)), p.fx.opacity() if p.fx.isEnabled() else 1.0,
                  bool(ex & 0x8), r.left, r.top, r.right, r.bottom, p.devicePixelRatioF(), " ".join(chips))

    # ---------------- jobs ----------------
    def on_pick(self, target):
        files = list(self.files)
        if not files:
            return
        if target == "a:trim":
            self.popup.hide()
            self.open_trim(files)
            return
        if target in ("a:size", "a:pages"):
            self.popup.hide()
            self.open_ask(target, files)
            return
        self.start(files, target, {}, "hover")

    def start(self, files, target, opts, origin):
        if self.prefs.get("after_convert") == "recycle" and not target.startswith("a:"):
            opts = dict(opts, recycle=True)
        if target == "a:compress":
            opts = dict(opts, crf=int(self.prefs.get("compress_crf")))
        items = [(f, target, opts) for f in files[:MAX_BATCH]]
        self.prefs.record([os.path.splitext(f)[1].lstrip(".") for f in files], target)
        b = self.jobs.submit(items, origin)
        if origin == "hover" or not self.popup.isVisible():
            self.popup.show_progress(b.id, self._title(b), self._sub(b), 0.0,
                                     pos=None if self.popup.isVisible() else QCursor.pos())
        self.update_status()
        if common.DEBUG:
            QTimer.singleShot(250, self.log_popup_state)
        return b

    def _verb(self, t):
        e = self.engine
        import extras
        if t in extras.SHARE:
            return "Preparing for " + {"a:square": "a square post", "a:web": "the web", "a:email": "email"}.get(t, e.label(t))
        if t in extras.ROTATE:
            return "Rotating"
        if t in extras.RESIZE or t in ("a:1080", "a:720", "a:480"):
            return "Resizing"
        return {"a:trim": "Trimming", "a:compress": "Compressing", "a:small": "Compressing",
                "a:audio": "Extracting audio", "a:strip": "Removing metadata", "a:size": "Shrinking",
                "a:pages": "Saving pages", "a:split": "Splitting pages"}.get(t) or "Converting to " + t.upper()

    def _title(self, b):
        return self._verb(b.target) if b.n == 1 else f"{min(b.done + 1, b.n)}/{b.n}  ·  {self._verb(b.target)}"

    def _sub(self, b):
        name = os.path.basename(b.items[0][0]) if b.n == 1 else f"{b.ok} done" + (f", {b.failed} failed" if b.failed else "")
        if len(name) > 34:
            name = name[:22] + "…" + name[-10:]
        left = self._eta(b)
        return f"{int(b.overall() * 100)}%  ·  " + (left + "  ·  " if left else "") + name

    @staticmethod
    def _eta(b):
        """"~1m 20s left" once there is enough progress for a stable estimate, else ""."""
        f, el = b.overall(), time.monotonic() - b.t0
        if f < 0.08 or el < 4:
            return ""
        s = int(el * (1 - f) / f)
        if s < 8:
            return ""
        return "~%dm %02ds left" % divmod(s, 60) if s >= 60 else "~%ds left" % s

    @staticmethod
    def _mb(n):
        return "%.1f MB" % (n / 1048576) if n >= 1048576 else "%d KB" % max(1, round(n / 1024))

    def on_progress(self, b):
        if self.popup.batch_id == b.id:
            self.popup.update_progress(self._title(b), self._sub(b), b.overall())
        self.update_status()

    def on_cancel(self):
        if self.popup.batch_id is not None:
            self.jobs.cancel(self.popup.batch_id)
            self.popup.update_progress("Cancelling…", "", self.popup.bar.value() / 1000)

    def on_done(self, b):
        self.update_status()
        verb = "Converted" if not b.target.startswith("a:") else self.engine.label(b.target)
        if b.outputs:
            self.last_reveal = b.outputs[0]
        if b.n == 1:
            if b.ok and os.path.isdir(b.outputs[0]):
                pages = sum(1 for f in os.listdir(b.outputs[0]) if os.path.isfile(os.path.join(b.outputs[0], f)))
                ok, title, sub = True, "Saved folder " + os.path.basename(b.outputs[0]), f"{pages} pages, {self._mb(b.bytes_out)}"
            elif b.ok:
                ok, title, sub = True, "Saved " + os.path.basename(b.outputs[0]), "Saved next to the original"
                if b.bytes_in and b.bytes_out:
                    sub = f"{self._mb(b.bytes_in)} → {self._mb(b.bytes_out)}"
                if b.recycled:
                    sub += "  ·  original in Recycle Bin"
            elif b.cancelled:
                ok, title, sub = False, "Cancelled", "Partial output removed"
            else:
                ok, title, sub = False, "Failed", (b.errors[0] if b.errors else "Conversion failed")
        else:
            ok = b.ok > 0
            title = f"{b.ok}/{b.n} done" + (f" → {b.target.upper()}" if not b.target.startswith("a:") else f" · {verb}")
            bits = []
            if b.failed:
                bits.append(f"{b.failed} failed" + (f": {b.errors[0]}" if b.errors else ""))
            if b.cancelled:
                bits.append(f"{b.cancelled} cancelled")
            sub = ", ".join(bits) or "Saved next to the originals"
        if b.token.notes and b.ok:
            sub = b.token.notes[0]
        import extras
        copied = bool(b.target in extras.SHARE and b.ok and self.copy_files(b.outputs))
        if copied:
            title = "Copied. Press Ctrl+V to send" if b.ok == 1 else f"{b.ok} files copied. Press Ctrl+V"
        shown = self.popup.batch_id == b.id and self.popup.isVisible()
        if shown:
            self.popup.show_done(ok, title, sub[:60], b.outputs[0] if b.outputs else None, openable=(b.n == 1 and b.ok and bool(b.outputs) and os.path.isfile(b.outputs[0])), hold=5000 if copied else 0)
            self.done_fg = user32.GetForegroundWindow()
            if common.DEBUG:
                QTimer.singleShot(150, self.log_popup_state)
        mode = self.prefs.get("notify")
        if mode == "always" or mode == "smart" and (not shown or b.n > 1 or b.origin != "hover"):
            if not (b.cancelled and not b.ok and not b.failed):  # the user cancelled: no need to tell them
                self.toast("Recaster", f"{title}\n{sub}"[:200], 5000)
        log.debug("done batch %d ok=%d failed=%d cancelled=%d", b.id, b.ok, b.failed, b.cancelled)

    # ---------------- clipboard, size/pages panel, file info ----------------
    @staticmethod
    def copy_files(paths):
        """Put the files themselves on the clipboard, so Ctrl+V attaches them in a chat or mail."""
        urls = [QUrl.fromLocalFile(p) for p in paths if os.path.isfile(p)]
        if not urls:
            return False
        cb = QApplication.clipboard()
        for _ in range(6):          # another program may be holding the clipboard for a moment
            data = QMimeData()
            data.setUrls(urls)
            cb.setMimeData(data)
            if cb.ownsClipboard() and cb.mimeData().hasUrls():
                return True
            time.sleep(0.05)
        log.error("could not put the file on the clipboard")
        return False

    def open_ask(self, target, files):
        if self.ask is None:
            self.ask = self.ui.AskPanel()
            self.ask.accepted.connect(lambda t, opts: self.start(list(self.ask.files), t, opts, "hover"))
        self.ask.open_for(target, files, QCursor.pos())

    def read_info(self, path):
        files = list(self.files)

        def work():
            import extras
            if len(files) > 1:
                total = 0
                for one in files:
                    try:
                        total += os.path.getsize(one)
                    except OSError:
                        pass
                rows = [("Files", str(len(files))), ("Total size", extras.human(total))]
            else:
                rows = extras.inspect(path)
            self.br.info.emit(path, rows)
        threading.Thread(target=work, daemon=True, name="info").start()

    def on_info(self, path, rows):
        if self.popup.state == "pick" and self.popup.tab == "info":
            self.popup.set_info(path, rows)

    def copy_sha(self, path):
        self.popup.btn_sha.setText("Reading file…")

        def work():
            import extras
            try:
                digest = extras.sha256(path)
            except OSError:
                digest = ""
            self.br.sha.emit(path, digest)
        threading.Thread(target=work, daemon=True, name="sha").start()

    def on_sha(self, path, digest):
        if digest:
            QApplication.clipboard().setText(digest)
        self.popup.btn_sha.setText("Copied ✓" if digest else "Could not read the file")
        QTimer.singleShot(1600, lambda: self.popup.btn_sha.setText("Copy SHA-256"))
        if digest and not (self.popup.isVisible() and self.popup.path == path):
            self.toast("Recaster", "SHA-256 copied to the clipboard", 3000)

    # ---------------- trim ----------------
    def open_trim(self, files):
        if self.trim is None:
            self.trim = self.ui.TrimPanel()
            self.trim.accepted.connect(self.trim_accepted)
        self.trim.open_for(files, QCursor.pos(), bool(self.prefs.get("trim_precise")))
        if common.DEBUG:
            QTimer.singleShot(300, lambda: log.debug("trim panel visible=%s active=%s focus=%s", self.trim.isVisible(),
                                                     self.trim.isActiveWindow(), self.trim.ea.hasFocus()))
        first = files[0]

        def probe():
            try:
                d = self.engine.probe_duration(first)
            except Exception:
                d = 0.0
            self.br.duration.emit(first, float(d))
        self.jobs._pool("light").submit(probe)

    def on_duration(self, path, d):
        if self.trim:
            self.trim.set_duration(path, d)

    def trim_accepted(self, opts):
        files = list(self.trim.files)
        if files:
            self.start(files, "a:trim", opts, "hover")

    # ---------------- IPC (right-click verbs) ----------------
    def on_ipc(self, msg):
        msg = valid_msg(msg)  # re-validate: anything could have written to the pipe
        if not msg or msg["cmd"] == "ping":
            return
        if msg["cmd"] == "welcome":
            self.show_welcome(first=False)
            return
        if msg["cmd"] == "quit":
            self.quit()
            return
        target = "a:trim" if msg["cmd"] == "trim" else msg["target"]
        lst = self.pending.setdefault(target, [])
        if not self.pending_t0:
            self.pending_t0 = time.monotonic()
        if msg["path"] not in lst and len(lst) < MAX_BATCH:
            lst.append(msg["path"])
        # Explorer launches one process per selected file; wait for the stragglers (bounded to 4 s).
        if time.monotonic() - self.pending_t0 < 4:
            self.collect.start()
        else:
            self.flush_pending()

    def flush_pending(self):
        self.collect.stop()
        pending, self.pending, self.pending_t0 = self.pending, {}, 0.0
        for target, files in pending.items():
            if not files:
                continue
            if target == "a:trim":
                self.open_trim(files)
            else:
                self.start(files, target, {}, "menu")

    def run(self):
        return self.qa.exec()
