"""Fast "which file is under this screen point" for File Explorer / Desktop.

Runs on ONE persistent worker thread (COM objects are apartment bound), keeps a raw IUIAutomation
instance + a CacheRequest so each UIA hop is a single cross-process round trip, and caches the
folder path per Explorer window (keyed by HWND + window title, which changes on navigation/tab switch).

All coordinates are PHYSICAL screen pixels (the calling process must be per-monitor DPI aware,
which Qt6 and the test scripts are).
"""
import os, time, ctypes, threading, logging
from collections import OrderedDict
from ctypes import wintypes

user32 = ctypes.windll.user32
GA_ROOT = 2

# UIA ids
P_RECT, P_CTYPE, P_NAME, P_CLASS, P_AID = 30001, 30003, 30005, 30012, 30011
T_LISTITEM, T_LIST, T_GROUP, T_DATAITEM, T_TREEITEM = 50007, 50008, 50026, 50029, 50024
EXPLORER_ROOTS = {"CabinetWClass", "ExploreWClass", "Progman", "WorkerW"}

log = logging.getLogger("hc.locate")
FOLDER_CACHE_MAX = 16   # Explorer windows remembered (bounded: closed windows fall out)
SEL_CAP = 500           # max selected items read for a batch


def _cls(hwnd):
    b = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, b, 256)
    return b.value


def _title(hwnd):
    b = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, b, 512)
    return b.value


def extensions_hidden():
    """Explorer's "File name extensions" switch (hidden is the Windows default)."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Advanced") as k:
            return winreg.QueryValueEx(k, "HideFileExt")[0] != 0
    except OSError:
        return True


def view_item_path(w, index):
    """Path of the item at `index` in an Explorer window's view. UI Automation numbers list items the same way."""
    import pythoncom
    from win32com.shell import shell, shellcon
    sp = w._oleobj_.QueryInterface(pythoncom.IID_IServiceProvider)
    browser = sp.QueryService(shell.SID_STopLevelBrowser, shell.IID_IShellBrowser)
    view = browser.QueryActiveShellView().QueryInterface(shell.IID_IFolderView)
    if not 0 <= index < view.ItemCount(shellcon.SVGIO_ALLVIEW):
        return None
    folder = view.GetFolder(shell.IID_IShellFolder)
    return folder.GetDisplayNameOf([view.Item(index)], shellcon.SHGDN_FORPARSING)


def root_at(x, y):
    h = user32.WindowFromPoint(wintypes.POINT(x, y))
    r = user32.GetAncestor(h, GA_ROOT) if h else 0
    return r, (_cls(r) if r else "")


class Locator:
    """Not thread safe: use only from the thread that created it."""

    def __init__(self):
        import pythoncom
        pythoncom.CoInitialize()
        import comtypes, comtypes.client
        import uiautomation as auto
        self.UIA = auto.uiautomation._AutomationClient.instance().UIAutomationCore
        self.ia = comtypes.client.CreateObject("{ff48dba4-60ef-4201-aa87-54103eef594e}",
                                               interface=self.UIA.IUIAutomation)
        cr = self.ia.CreateCacheRequest()
        for p in (P_RECT, P_CTYPE, P_NAME, P_CLASS, P_AID):
            cr.AddProperty(p)
        self.cr = cr
        self.walker = self.ia.ControlViewWalker
        self.cond_item = self.ia.CreatePropertyCondition(P_CTYPE, T_LISTITEM)
        self.folder_cache = OrderedDict()  # (hwnd, title) -> [(path, shellwindow)], LRU-bounded
        self.sel_cache = None  # (key, paths) of the last multi-selection read
        self.desktop_dirs = self._desktop_dirs()

    # ---------- UIA ----------
    @staticmethod
    def _info(el):
        r = el.CachedBoundingRectangle
        return el.CachedControlType, el.CachedName or "", el.CachedClassName or "", (r.left, r.top, r.right, r.bottom)

    @staticmethod
    def _index(el):
        try:
            aid = el.CachedAutomationId or ""
        except Exception:
            return None
        return int(aid) if aid.isdigit() else None

    def item_at(self, x, y):
        """-> (name, rect, how) or (None, None, reason). Also sets self.hit_index (position in the view)."""
        self.hit_index = None
        el = self.ia.ElementFromPointBuildCache(self.UIA.tagPOINT(x, y), self.cr)
        chain, container = [], None
        for _ in range(4):  # Edit/Image label -> ListItem -> Group -> List
            if not el:
                break
            ct, name, cls, rect = self._info(el)
            chain.append((ct, name[:40], cls))
            if ct in (T_LISTITEM, T_DATAITEM) and name:
                self.hit_index = self._index(el)
                return name, rect, "hit"
            if ct == T_TREEITEM:
                return None, None, "tree"
            if ct in (T_GROUP, T_LIST) and cls != "UIGroupHeader":
                container = el
                break
            el = self.walker.GetParentElementBuildCache(el, self.cr)
        if container is None:
            return None, None, f"no container {chain}"
        # Point is in a gap / under a short label / beside an icon: hit-test the container's items
        # ourselves with "cell" tolerance. One round trip fetches every item with its rect.
        arr = container.FindAllBuildCache(self.UIA.TreeScope_Descendants if chain[-1][0] == T_LIST
                                          else self.UIA.TreeScope_Children, self.cond_item, self.cr)
        items, indexes = [], {}
        for i in range(arr.Length):
            item = arr.GetElement(i)
            _, name, _, r = self._info(item)
            if name and r[2] > r[0]:
                items.append((name, r))
                indexes[(name, r)] = item
        best = self._cell_hit(items, x, y)
        if best:
            self.hit_index = self._index(indexes[best])
            return best[0], best[1], f"cell({len(items)})"
        return None, None, f"empty({len(items)}) {chain}"

    @staticmethod
    def _cell_hit(items, x, y, slack=8):
        # 1) Same row band: rows share 'top'; a row's cell extends to the tallest item's bottom.
        rowbottom = {}
        for _, r in items:
            rowbottom[r[1]] = max(rowbottom.get(r[1], 0), r[3])
        best, bd = None, 1e9
        for name, r in items:
            if r[0] - slack <= x < r[2] + slack and r[1] - slack <= y < rowbottom[r[1]] + slack:
                cx = (r[0] + r[2]) / 2
                d = abs(x - cx)
                if d < bd:
                    best, bd = (name, r), d
        if best:
            return best
        # 2) Plain nearest-rect within slack (list/details rows, odd layouts).
        for name, r in items:
            dx = max(r[0] - x, 0, x - r[2] + 1)
            dy = max(r[1] - y, 0, y - r[3] + 1)
            d = (dx * dx + dy * dy) ** 0.5
            if d < bd:
                best, bd = (name, r), d
        return best if bd <= slack else None

    # ---------- folder ----------
    @staticmethod
    def _desktop_dirs():
        out = []
        try:
            from win32com.shell import shell, shellcon
            for c in (shellcon.CSIDL_DESKTOPDIRECTORY, shellcon.CSIDL_COMMON_DESKTOPDIRECTORY):
                try:
                    out.append(shell.SHGetFolderPath(0, c, None, 0))
                except Exception:
                    pass
        except Exception:
            pass
        if not out:
            out = [os.path.join(os.environ["USERPROFILE"], "Desktop")]
        return out

    def folders_for(self, hwnd, cls, refresh=False):
        """-> list of (path, shellwindow) candidates, best first."""
        if cls in ("Progman", "WorkerW"):
            return [(d, None) for d in self.desktop_dirs]
        key = (hwnd, _title(hwnd))
        if not refresh and key in self.folder_cache:
            self.folder_cache.move_to_end(key)
            return self.folder_cache[key]
        import win32com.client as wc
        mine, others = [], []
        title = key[1]
        for w in wc.Dispatch("Shell.Application").Windows():
            try:
                if w.HWND != hwnd:
                    continue
                doc = w.Document
                p = doc.Folder.Self.Path
                loc = w.LocationName or ""
                # Active tab's name is the prefix of the window title ("Downloads - File Explorer").
                (mine if loc and title.startswith(loc) else others).append((p, w))
            except Exception:
                pass
        res = mine + others
        for k in [k for k in self.folder_cache if k[0] == hwnd]:
            del self.folder_cache[k]
        self.folder_cache[key] = res
        while len(self.folder_cache) > FOLDER_CACHE_MAX:
            self.folder_cache.popitem(last=False)
        return res

    @staticmethod
    def _matches(folder, name, hidden):
        """Every file in `folder` that Explorer could be showing as `name`."""
        if not os.path.isdir(folder):
            return []
        direct = os.path.join(folder, name)
        found = [direct] if os.path.isfile(direct) else []
        if found and not hidden:
            return found                  # full names are shown, so this is the one
        try:
            for e in os.scandir(folder):  # extensions hidden: match on stem
                if os.path.splitext(e.name)[0] == name and e.is_file():
                    found.append(e.path)
        except OSError:
            pass
        return found

    @classmethod
    def _match(cls, folder, name, hidden=None):
        """The one file shown as `name`, or None if there is none, or more than one could be it."""
        found = cls._matches(folder, name, extensions_hidden() if hidden is None else hidden)
        return found[0] if len(found) == 1 else None

    @staticmethod
    def _by_index(w, index, name):
        """The file at that position in the window, if its name agrees with what is under the cursor."""
        if w is None or index is None:
            return None
        try:
            p = view_item_path(w, index)
        except Exception:
            log.debug("view lookup failed", exc_info=True)
            return None
        if not p or not os.path.isfile(p):
            return None
        base = os.path.basename(p)
        return p if name in (base, os.path.splitext(base)[0]) else None

    @staticmethod
    def _match_virtual(w, name):
        """Virtual folders (Home/Recent/Gallery/search): ask the view for the item's real path."""
        try:
            items = w.Document.Folder.Items()
            for i in range(min(items.Count, 400)):
                it = items.Item(i)
                if it.Name == name:
                    p = it.Path
                    return p if os.path.isfile(p) else None
        except Exception:
            pass
        return None

    def path_for(self, hwnd, cls, name, index=None):
        """-> (path or None, shell window the file was found in or None). When several files share the shown
        name, only the window's own item number decides; guessing could convert the wrong file."""
        hidden = extensions_hidden()
        for refresh in (False, True):
            cands = self.folders_for(hwnd, cls, refresh)
            for p, w in cands:
                found = self._matches(p, name, hidden)
                if len(found) == 1:
                    return found[0], w
                if found:
                    hit = self._by_index(w, index, name)
                    if hit and os.path.normcase(os.path.dirname(hit)) == os.path.normcase(os.path.normpath(p)):
                        return hit, w
                    continue
                if os.path.isdir(os.path.join(p, name)):
                    return None, None  # it's a folder in a known-good location; no need to refresh
            for p, w in cands:
                if w is not None and not os.path.isdir(p):
                    hit = self._match_virtual(w, name)
                    if hit:
                        return hit, w
            if cls in ("Progman", "WorkerW"):
                break
        return None, None

    def selection(self, w, path):
        """All selected file paths of that Explorer view if `path` is one of >1 selected items, else None.
        Cheap when nothing/one thing is selected (one Count call); big selections are cached by
        (count, first, last) so gliding over files doesn't re-read them."""
        if w is None:
            return None
        items = w.Document.SelectedItems()
        n = items.Count
        if n < 2:
            return None
        key = (w.HWND, n, items.Item(0).Path, items.Item(n - 1).Path)
        if self.sel_cache and self.sel_cache[0] == key:
            paths = self.sel_cache[1]
        else:
            paths = []
            for i in range(min(n, SEL_CAP)):
                try:
                    paths.append(items.Item(i).Path)
                except Exception:
                    pass
            self.sel_cache = (key, paths)
        np = os.path.normcase(path)
        if not any(os.path.normcase(p) == np for p in paths):
            return None
        return paths

    # ---------- entry ----------
    def lookup(self, x, y):
        """-> (path or None, info dict)."""
        t0 = time.perf_counter()
        info = {}
        hwnd, cls = root_at(x, y)
        info["root"] = cls
        if cls not in EXPLORER_ROOTS:
            return None, info
        name, rect, how = self.item_at(x, y)
        info["how"] = how
        info["uia_ms"] = round((time.perf_counter() - t0) * 1000)
        if not name:
            return None, info
        info["name"] = name
        info["rect"] = rect
        path, w = self.path_for(hwnd, cls, name, self.hit_index)
        if path and cls in ("CabinetWClass", "ExploreWClass"):
            try:
                sel = self.selection(w, path)
                if sel:
                    info["sel"] = sel
            except Exception:
                log.debug("selection read failed", exc_info=True)
        info["ms"] = round((time.perf_counter() - t0) * 1000)
        info["t_done"] = time.perf_counter()
        return path, info


class LookupWorker:
    """Single background thread; submit() keeps only the newest request (latest wins)."""

    def __init__(self, on_result):
        self.on_result = on_result
        self.cv = threading.Condition()
        self.req = None
        self.busy = False
        threading.Thread(target=self._run, daemon=True, name="lookup").start()

    def submit(self, x, y, tag=None):
        with self.cv:
            self.req = (x, y, tag)
            self.cv.notify()

    def _run(self):
        loc = None
        while True:
            with self.cv:
                while self.req is None:
                    self.cv.wait()
                x, y, tag = self.req
                self.req = None
                self.busy = True
            try:
                if loc is None:
                    loc = Locator()
                if x is None:  # warm-up request
                    continue
                path, info = loc.lookup(x, y)
            except Exception:
                log.error("lookup error", exc_info=True)
                path, info = None, {"err": True}
                loc = None  # rebuild COM objects next time (e.g. Explorer restarted)
            finally:
                self.busy = False
            try:
                self.on_result(x, y, tag, path, info)
            except Exception:
                log.error("result error", exc_info=True)
