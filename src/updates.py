"""Optional "tell me when a new version is out" (off until the user turns it on), and the What's new list.

This is the ONLY file in Recaster that can use the network (tests/test_updates.py checks that). Converting
never needs it. When the switch is on it reads one small file a day, whats-new.json on Recaster's website.
It sends no version number, no identifier and nothing about the user or their files. It never downloads or
installs an update: the Download button opens the project's page in the browser.
"""
import json
import logging
import re

import common

log = logging.getLogger("hc.updates")
DOWNLOAD_URL = common.RELEASES_URL + "/latest"
# Our own site, not GitHub: its API allows 60 requests an hour per internet address (shared by everyone behind
# the same provider) and its file servers are unreachable on some networks. What comes back is only ever shown
# as plain text; the Download button always opens DOWNLOAD_URL.
NEWS_URL = common.SITE_URL + "/whats-new.json"
DAY = 24 * 3600
MAX_BYTES = 256 * 1024
MAX_VERSIONS, MAX_ITEMS, MAX_CHARS = 5, 8, 200

# Shown once after an update, from this file, so it needs no internet. tools/release.py writes the same list to
# whats-new.json for the website. Newest first; keep a few older versions for people who skip some.
WHATS_NEW = {
    "1.1.2": [
        "Recaster can tell you when a new version is out. It stays off until you turn it on.",
        "Security: disguised web links in documents can no longer make your PC go online during a conversion.",
        "MP4 and MOV copies don't include subtitles. Recaster now says so and keeps your original.",
        "Sizes like 1,500 MB are read correctly.",
        "Trim times just under a full minute are shown correctly.",
    ],
}


def version(text):
    """'v1.2.3' or '1.2.3' -> (1, 2, 3); anything else -> None."""
    m = re.fullmatch(r"v?(\d{1,4})\.(\d{1,4})\.(\d{1,4})", text, re.ASCII) if isinstance(text, str) else None
    return tuple(map(int, m.groups())) if m else None


def is_newer(a, b):
    a, b = version(a), version(b)
    return bool(a and b and a > b)


def _plain(text):
    """One change as plain text: no control or text-direction characters, and not too long."""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    return text if len(text) <= MAX_CHARS else text[:MAX_CHARS - 1].rstrip() + "…"


def _changes(items):
    out = [_plain(i) for i in items if isinstance(i, str)] if isinstance(items, list) else []
    return [i for i in out if i][:MAX_ITEMS]


def parse(raw, current=common.VERSION):
    """whats-new.json ({version: [change, ...]}) -> [(version, [change, ...])], newest first, only versions
    newer than this one."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("unexpected answer")
    new = sorted((v for v in data if is_newer(v, current)), key=version, reverse=True)
    return [(".".join(map(str, version(v))), _changes(data[v])) for v in new[:MAX_VERSIONS]]


def due(enabled, saved, now):
    """Ask GitHub now? Only when switched on, and at most once a day (a clock set back doesn't block it)."""
    if not enabled:
        return False
    at = saved.get("at") if isinstance(saved, dict) else None
    return not isinstance(at, (int, float)) or not 0 <= now - at < DAY


def remembered(saved, current=common.VERSION):
    """The last answer from state.json, checked again: the file can be edited, and Recaster may be newer now."""
    news = saved.get("news") if isinstance(saved, dict) else None
    return parse(json.dumps(news), current) if isinstance(news, dict) else []


def _get(url):
    """One GET with Windows' own web client: certificates checked by Windows, no cookies, no sign-in."""
    import pythoncom
    from win32com.client import dynamic
    pythoncom.CoInitialize()
    try:
        r = dynamic.Dispatch("WinHttp.WinHttpRequest.5.1")
        r.SetTimeouts(10000, 10000, 10000, 15000)
        r.Open("GET", url, False)
        r.SetAutoLogonPolicy(2)  # never send Windows credentials
        r.SetRequestHeader("User-Agent", "Recaster")  # without it Windows names its own web client
        r.Send()
        if r.Status != 200:
            raise OSError(f"HTTP {r.Status}")
        body = bytes(r.ResponseBody)
        if len(body) > MAX_BYTES:
            raise ValueError("answer too large")
        return body
    finally:
        r = None
        pythoncom.CoUninitialize()


def fetch():
    """Runs on a background thread. Returns the newer versions (maybe none), or None if the check failed:
    being offline is normal, so that stays silent and is tried again an hour later."""
    try:
        return parse(_get(NEWS_URL))
    except Exception as e:
        log.debug("update check failed: %s", type(e).__name__)
        return None
