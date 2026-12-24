"""The optional update check: off means no request at all, the answer is never trusted, and no other file
in the app can use the network."""
import ast
import http.server
import json
import pathlib
import threading
from types import SimpleNamespace

import pytest

import common
import prefs
import updates

SRC = pathlib.Path(updates.__file__).parent


def answer(**versions):
    return json.dumps({k.replace("_", "."): v for k, v in versions.items()}).encode()


# ---------- the offline promise ----------
def test_only_updates_py_can_use_the_network():
    libs = {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "requests", "httpx", "aiohttp", "urllib3",
            "xmlrpc", "asyncio"}
    for f in SRC.glob("*.py"):
        text = f.read_text(encoding="utf-8")
        used = set()
        for n in ast.walk(ast.parse(text)):
            if isinstance(n, ast.Import):
                used |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom):
                used |= {n.module or ""} | {f"{n.module}.{a.name}" for a in n.names}
        used = {u for u in used if not u.startswith("urllib.parse")}  # only decodes %20 and the like
        bad = {u for u in used if u.split(".")[0] in libs or "QtNetwork" in u or "QtWebEngine" in u}
        assert not bad, (f.name, bad)
        if f.name != "updates.py":
            for client in ("winhttp", "xmlhttp", "wininet", "urlmon", "curl.exe", "invoke-webrequest"):
                assert client not in text.lower(), (f.name, client)


def test_it_is_off_until_the_user_turns_it_on():
    assert prefs.DEFAULTS["update_check"] is False


class FakeApp:
    """The tray app's update methods with the network, the disk and the screen replaced."""

    def __init__(self, monkeypatch, on, found=None, notify="smart", state=None):
        import tray
        self.settings, self.state, self.asked, self.toasts = {"update_check": on, "notify": notify}, state or {}, 0, []
        self.prefs = SimpleNamespace(get=self.settings.get, set_settings=self.settings.update)
        self.checking, self.newer = False, []
        self.a_update = SimpleNamespace(setText=lambda t: None, setVisible=lambda v: setattr(self, "menu_item", v))
        self.br = SimpleNamespace(update=SimpleNamespace(emit=lambda r: setattr(self, "result", r)))
        for n in ("check_updates", "on_update", "set_newer", "set_update_check", "show_update"):
            setattr(self, n, getattr(tray.App, n).__get__(self))
        self.toast = lambda title, *a: self.toasts.append(title)

        def fetch():
            self.asked += 1
            return found

        class Now:  # a thread that runs at once
            def __init__(self, target, **kw):
                self.start = target
        monkeypatch.setattr(updates, "fetch", fetch)
        monkeypatch.setattr(tray.threading, "Thread", Now)
        monkeypatch.setattr(common, "read_state", lambda: dict(self.state))
        monkeypatch.setattr(common, "write_state", lambda **kv: self.state.update(kv))


def test_nothing_is_requested_while_it_is_off(monkeypatch):
    app = FakeApp(monkeypatch, on=False, state={"update": {"at": 0, "news": {"99.0.0": ["x"]}}})
    for _ in range(50):
        app.check_updates()
    assert app.asked == 0 and app.menu_item is False


def test_one_request_a_day_and_one_notification_per_version(monkeypatch):
    app = FakeApp(monkeypatch, on=True, found=[("99.0.0", ["New thing"])])
    clock = [1_000_000.0]
    import tray
    monkeypatch.setattr(tray.time, "time", lambda: clock[0])
    for hour in range(72):
        app.check_updates()
        if app.checking:
            app.on_update(app.result)
        clock[0] += 3600
    assert app.asked == 3
    assert app.toasts == ["Recaster 99.0.0 is out"] and app.menu_item is True


def test_a_failed_check_is_silent_and_tried_again(monkeypatch):
    app = FakeApp(monkeypatch, on=True, found=None)
    for _ in range(2):
        app.check_updates()
        app.on_update(app.result)
    assert app.asked == 2 and app.toasts == [] and app.state == {}


def test_an_answer_that_arrives_after_switching_off_is_ignored(monkeypatch):
    app = FakeApp(monkeypatch, on=True, found=[("99.0.0", [])])
    app.check_updates()
    app.set_update_check(False)
    app.on_update(app.result)
    assert app.toasts == [] and app.menu_item is False and app.state == {}


def test_notifications_never_is_respected(monkeypatch):
    app = FakeApp(monkeypatch, on=True, found=[("99.0.0", [])], notify="never")
    app.check_updates()
    app.on_update(app.result)
    assert app.toasts == [] and app.menu_item is True


def test_the_request_says_nothing_about_the_user():
    seen = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append((self.path, {k.lower(): v for k, v in self.headers.items()}, self.headers.get("Content-Length")))
            self.send_response(200)
            self.send_header("Set-Cookie", "id=1")
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        for _ in range(2):  # the second request must not carry the cookie back
            assert updates._get(f"http://127.0.0.1:{srv.server_port}/x") == b"[]"
    finally:
        srv.shutdown()
    for path, headers, length in seen:
        assert path == "/x" and length is None
        assert headers.pop("host") and headers.pop("connection").lower() == "keep-alive"
        assert headers.pop("accept", "*/*") == "*/*"
        assert headers == {"user-agent": "Recaster"}


# ---------- reading the answer ----------
def test_newer_versions_newest_first():
    raw = answer(v1_2_0=["b"], v1_10_0=["c"], v1_1_0=["old"], v1_1_1=["now"])
    assert updates.parse(raw, "1.1.1") == [("1.10.0", ["c"]), ("1.2.0", ["b"])]


@pytest.mark.parametrize("name", ["nightly", "9.0", "", "9.0.0; calc", "9.0.0-beta", "-9.0.0", "9.0.0.0", "٩.0.0"])
def test_a_name_that_is_not_a_version_is_skipped(name):
    assert updates.parse(json.dumps({name: ["x"]}), "1.0.0") == []


@pytest.mark.parametrize("raw", [b"", b"<html>login</html>", b"[]", b"null", b"\xff\xfe", b"5"])
def test_a_wrong_answer_never_reaches_the_app(monkeypatch, raw):
    monkeypatch.setattr(updates, "_get", lambda url: raw)
    assert updates.fetch() is None


def test_changes_are_bounded_plain_text():
    raw = answer(v9_0_0=["a" * 5000, "", None, 5] + ["\x1b[31mred\u202etxt.exe\x00"] * 50, v8_0_0="not a list")
    (_, out), (_, empty) = updates.parse(raw, "1.0.0")
    assert empty == [] and len(out) == updates.MAX_ITEMS and all(len(s) <= updates.MAX_CHARS for s in out)
    assert all(c.isprintable() for s in out for c in s)


@pytest.mark.parametrize("saved", [None, [], {}, {"news": 5}, {"news": [["2.0.0", ["a"]]]}, {"news": {"x": ["a"], "0.1.0": ["a"]}}])
def test_a_damaged_state_file_shows_nothing(saved):
    assert updates.remembered(saved, "1.1.1") == []


def test_the_reminder_goes_away_after_updating():
    saved = {"at": 1, "news": {"1.2.0": ["a"]}}
    assert updates.remembered(saved, "1.1.1") == [("1.2.0", ["a"])]
    assert updates.remembered(saved, "1.2.0") == []


@pytest.mark.parametrize("saved, expected", [(None, True), ({"at": "x"}, True), ({"at": 1000}, False),
                                             ({"at": 1000 - 86400}, True), ({"at": 5000}, True)])
def test_due_once_a_day_even_if_the_clock_was_wrong(saved, expected):
    assert updates.due(True, saved, 1000) is expected
    assert updates.due(False, saved, 1000) is False


# ---------- What's new ----------
def test_every_release_has_a_short_list_of_changes():
    items = updates.WHATS_NEW[common.VERSION]
    assert 1 <= len(items) <= updates.MAX_ITEMS
    assert updates.parse(json.dumps(updates.WHATS_NEW), "1.1.1")[0] == (common.VERSION, items)  # nothing cut off


@pytest.mark.parametrize("state, shown", [({"welcomed": "1.1.1"}, True), ({"welcomed": "1.0.0", "news": "1.1.1"}, True),
                                          ({"welcomed": common.VERSION}, False), ({"news": common.VERSION}, False),
                                          ({"welcomed": "1.0.0", "news": common.VERSION}, False), ({"news": "99.0.0"}, False)])
def test_whats_new_is_shown_once_after_an_update(monkeypatch, state, shown):
    import tray
    opened = []
    monkeypatch.setattr(common, "read_state", lambda: dict(state))
    monkeypatch.setattr(common, "write_state", lambda **kv: state.update(kv))
    app = SimpleNamespace(open_news=lambda v, available: opened.append(v[0][0]))
    tray.App.show_whats_new(app)
    tray.App.show_whats_new(app)
    assert opened == ([common.VERSION] if shown else [])


def test_the_address_and_the_button_point_at_the_project():
    assert updates.NEWS_URL == "https://getrecaster.vercel.app/whats-new.json"
    assert updates.DOWNLOAD_URL == common.REPO_URL + "/releases/latest"
