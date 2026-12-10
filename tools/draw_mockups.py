"""Draw the vector mock-ups used in README and the guides (docs/assets/*.svg).

They are illustrations, not screenshots: colours and layout follow ui.CSS so they look like the real popup.
Run:  python tools/draw_mockups.py
"""
import os
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "docs", "assets")
FONT = "Segoe UI, Arial, sans-serif"
ACCENT = "#1c1c20"      # graphite (palette B): chrome, callouts, keycap
GO = "#4fc29b"          # Patina green: progress / success only
STOP = "#ff8a8d"        # Signal red: cancel / error only
INK = "#1c1c28"         # text on white pages
TILE = "#d6d6ea"        # neutral tile glyph colour
CAT = {}                # chips are neutral now (no per-category colours)
BADGE = {k: TILE for k in ("image", "video", "audio", "pdf", "data", "doc")}


def tw(text, px=11, bold=True):
    """Rough text width for Segoe UI."""
    w = 0
    for ch in text:
        w += 0.36 if ch in "il.,:;'|!" else 0.82 if ch in "MW" else 0.72 if ch.isupper() else 0.56 if ch != " " else 0.3
        w += 0.03 if bold else 0
    return w * px


def svg(w, h, body, title, desc=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" role="img" '
            f'font-family="{FONT}"><title>{escape(title)}</title><desc>{escape(desc)}</desc>{body}</svg>\n')


def chip(x, y, text, cat, hover=False, key=None):
    w = tw(text) + 22 + (13 if key else 0)
    if hover:
        fill, edge, fg = "rgba(255,255,255,0.12)", "rgba(255,255,255,0.45)", "#f2f2f4"
    else:
        fill, edge, fg = "rgba(255,255,255,0.055)", "rgba(255,255,255,0.085)", "#e9e9f3"
    tx = x + 11
    s = (f'<rect x="{x}" y="{y}" width="{w:.0f}" height="26" rx="8" fill="{fill}" stroke="{edge}"/>'
         f'<text x="{tx}" y="{y + 17}" font-size="11" font-weight="600" fill="{fg}">{escape(text)}</text>')
    if key:
        s += f'<text x="{x + w - 13:.0f}" y="{y + 17}" font-size="11" fill="#8a8aa0">{key}</text>'
    return s, w


def badge(x, y, text, color, size=34):
    return (f'<rect x="{x + .5}" y="{y + .5}" width="{size - 1}" height="{size - 1}" rx="9" fill="{color}" fill-opacity="0.18" '
            f'stroke="{color}" stroke-opacity="0.43"/><text x="{x + size / 2}" y="{y + size / 2 + 4}" text-anchor="middle" '
            f'font-size="{10 if len(text) > 3 else 11 if len(text) > 1 else 16}" font-weight="700" fill="{color}">{escape(text)}</text>')


TABS = ("Most used", "Convert", "Share", "Edit", "Info")


def popup(x, y, title, sub, icon, items, tab="Most used", hover=None, width=292):
    """Returns (svg, w, h). items: button labels of the open tab (two columns)."""
    cx, cy = x + 12, y + 10
    inner = [icon(cx, cy),
             f'<text x="{cx + 43}" y="{cy + 15}" font-size="12" font-weight="600" fill="#f2f2f7">{escape(title)}</text>',
             f'<text x="{cx + 43}" y="{cy + 30}" font-size="11" fill="#9d9db2">{escape(sub)}</text>']
    cy += 44
    inner.append(f'<rect x="{cx}" y="{cy}" width="{width - 24}" height="1" fill="#ffffff" fill-opacity="0.08"/>')
    cy += 18
    tx = cx
    for name in TABS:
        w = tw(name, 11)
        on = name == tab
        inner.append(f'<text x="{tx:.0f}" y="{cy}" font-size="11" font-weight="600" fill="{"#f2f2f7" if on else "#9d9db2"}">{name}</text>')
        if on:
            inner.append(f'<rect x="{tx:.0f}" y="{cy + 7}" width="{w:.0f}" height="2" fill="#f2f2f4"/>')
        tx += w + 15
    cy += 17
    bw = (width - 24 - 6) / 2
    for i, t in enumerate(items):
        bx, by = cx + (i % 2) * (bw + 6), cy + (i // 2) * 35
        hot = t == hover
        inner.append(f'<rect x="{bx:.0f}" y="{by}" width="{bw:.0f}" height="30" rx="8" '
                     f'fill="{"#f2f2f4" if hot else "rgba(255,255,255,0.055)"}" stroke="rgba(255,255,255,0.09)"/>'
                     f'<text x="{bx + 10:.0f}" y="{by + 19}" font-size="11" fill="#8a8aa0">{i + 1}</text>'
                     f'<text x="{bx + 24:.0f}" y="{by + 19}" font-size="11" font-weight="600" '
                     f'fill="{"#111114" if hot else "#e9e9f3"}">{escape(t)}</text>')
    h = cy - y + ((len(items) + 1) // 2) * 35 + 7
    frame = (f'<rect x="{x + 1}" y="{y + 1}" width="{width - 2}" height="{h - 2}" rx="14" fill="#14141c" fill-opacity="0.98" '
             f'stroke="#ffffff" stroke-opacity="0.14"/>')
    shadow = f'<rect x="{x + 4}" y="{y + 8}" width="{width - 2}" height="{h - 2}" rx="14" fill="#000" fill-opacity="0.18"/>'
    return shadow + frame + "".join(inner), width, h


def cursor(x, y, s=1.0):
    pts = [(0, 0), (0, 20), (5, 15), (9, 23), (12, 21), (8, 14), (14, 14)]
    d = "M" + " L".join(f"{x + px * s:.1f},{y + py * s:.1f}" for px, py in pts) + " Z"
    return f'<path d="{d}" fill="#ffffff" stroke="#111827" stroke-width="1.3" stroke-linejoin="round"/>'


def file_icon(x, y, ext, color, name, selected=False, hovered=False):
    out = []
    if selected or hovered:
        out.append(f'<rect x="{x - 10}" y="{y - 8}" width="84" height="98" rx="6" fill="{"#cce4f7" if selected else "#e5f1fb"}" '
                   f'stroke="{"#99c9ef" if selected else "#cde6f7"}"/>')
    d = f"M{x + 8},{y} H{x + 44} L{x + 56},{y + 12} V{y + 62} H{x + 8} Z"
    out.append(f'<path d="{d}" fill="#ffffff" stroke="#9ca3af" stroke-width="1.2"/>')
    out.append(f'<path d="M{x + 44},{y} V{y + 12} H{x + 56}" fill="none" stroke="#9ca3af" stroke-width="1.2"/>')
    out.append(f'<rect x="{x + 12}" y="{y + 36}" width="40" height="16" rx="3" fill="{color}"/>')
    out.append(f'<text x="{x + 32}" y="{y + 48}" text-anchor="middle" font-size="9" font-weight="700" fill="#fff">{ext}</text>')
    out.append(f'<text x="{x + 32}" y="{y + 80}" text-anchor="middle" font-size="11" fill="#111827">{escape(name)}</text>')
    return "".join(out)


def explorer(x, y, w, h, title="Pictures", path="This PC › Pictures"):
    return (f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="#ffffff" stroke="#d1d5db"/>'
            f'<path d="M{x},{y + 10} a10,10 0 0 1 10,-10 H{x + w - 10} a10,10 0 0 1 10,10 V{y + 34} H{x} Z" fill="#eef0f4"/>'
            f'<rect x="{x + 10}" y="{y + 7}" width="150" height="27" rx="6" fill="#ffffff"/>'
            f'<text x="{x + 22}" y="{y + 25}" font-size="12" fill="#111827">📁 {escape(title)}</text>'
            f'<text x="{x + w - 70}" y="{y + 23}" font-size="13" fill="#6b7280">—   ▢   ✕</text>'
            f'<rect x="{x}" y="{y + 34}" width="{w}" height="38" fill="#f9fafb"/>'
            f'<text x="{x + 16}" y="{y + 58}" font-size="12" fill="#6b7280">←  →  ↑    </text>'
            f'<rect x="{x + 90}" y="{y + 42}" width="{w - 290}" height="24" rx="5" fill="#ffffff" stroke="#e5e7eb"/>'
            f'<text x="{x + 102}" y="{y + 59}" font-size="12" fill="#374151">{escape(path)}</text>'
            f'<rect x="{x + w - 186}" y="{y + 42}" width="170" height="24" rx="5" fill="#ffffff" stroke="#e5e7eb"/>'
            f'<text x="{x + w - 174}" y="{y + 59}" font-size="12" fill="#9ca3af">Search</text>'
            f'<rect x="{x}" y="{y + 72}" width="140" height="{h - 72}" fill="#f9fafb"/>'
            + "".join(f'<text x="{x + 18}" y="{y + 100 + i * 26}" font-size="12" fill="#374151">{t}</text>'
                      for i, t in enumerate(["🏠 Home", "🖥 Desktop", "⬇ Downloads", "📄 Documents", "🖼 Pictures",
                                             "🎵 Music", "🎬 Videos"][: max(0, (h - 90) // 26)])))


def keycap(x, y, text="⇧ Shift", w=92):
    return (f'<rect x="{x}" y="{y + 4}" width="{w}" height="40" rx="9" fill="#000000" fill-opacity="0.35"/>'
            f'<rect x="{x}" y="{y}" width="{w}" height="40" rx="9" fill="#1c1c20" stroke="#ffffff" stroke-opacity="0.45" stroke-width="1.5"/>'
            f'<text x="{x + w / 2}" y="{y + 26}" text-anchor="middle" font-size="15" font-weight="700" fill="#fff">{text}</text>')


def callout(x, y, n, text, anchor="start"):
    return (f'<circle cx="{x}" cy="{y}" r="12" fill="{ACCENT}"/><text x="{x}" y="{y + 5}" text-anchor="middle" font-size="13" '
            f'font-weight="800" fill="#fff">{n}</text>'
            f'<text x="{x + (18 if anchor == "start" else -18)}" y="{y + 5}" text-anchor="{anchor}" font-size="13" '
            f'font-weight="600" fill="#1c1c28">{escape(text)}</text>')


VIDEO_TOP = ["WhatsApp", "Discord", "Trim…", "To MP3"]


def mock_hover():
    W, H = 960, 470
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>', explorer(20, 20, 600, 430, "Videos", "This PC › Videos")]
    files = [("MP4", "#475569", "holiday.mp4"), ("PNG", "#0d9488", "photo.png"), ("PDF", "#dc2626", "notes.pdf"),
             ("DOCX", "#2563eb", "letter.docx"), ("MP3", "#d97706", "song.mp3"), ("HEIC", "#0d9488", "IMG_0042.heic")]
    for i, (ext, col, name) in enumerate(files):
        fx, fy = 180 + (i % 4) * 100, 112 + (i // 4) * 120
        b.append(file_icon(fx, fy, ext, col, name, hovered=(i == 0)))
    b.append(keycap(40, 390))
    s, w, h = popup(250, 168, "holiday.mp4", "MP4  ·  48.2 MB", lambda x, y: badge(x, y, "MP4", BADGE["video"]),
                    VIDEO_TOP, hover="Discord")
    b.append(s)
    b.append(cursor(236, 150))
    # callouts
    b.append(callout(716, 120, 1, "Point at a file"))
    b.append(callout(716, 168, 2, "Hold Shift"))
    b.append(callout(716, 216, 3, "Click what you need"))
    b.append(f'<text x="704" y="268" font-size="12.5" fill="#475569">The new file is saved next to</text>'
             f'<text x="704" y="286" font-size="12.5" fill="#475569">the original: holiday (Discord).mp4</text>'
             f'<text x="704" y="318" font-size="12.5" fill="#475569">and copied, so Ctrl+V sends it.</text>'
             f'<text x="704" y="350" font-size="12.5" fill="#475569">Shortcut: press 1 to 9 to pick the</text>'
             f'<text x="704" y="368" font-size="12.5" fill="#475569">button with the number beside it.</text>')
    return svg(W, H, "".join(b), "Recaster popup over File Explorer (illustration)",
               "A File Explorer window with a video file under the mouse pointer and the Recaster popup offering formats and actions.")


def card(x, y, w, h):
    return (f'<rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="14" fill="#000" fill-opacity="0.18"/>'
            f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="{h - 2}" rx="14" fill="#14141c" fill-opacity="0.98" '
            f'stroke="#fff" stroke-opacity="0.14"/>')


def mock_states():
    W, H = 1220, 215
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    head = lambda x, t: f'<text x="{x}" y="24" font-size="13" font-weight="700" fill="{INK}">{t}</text>'
    # 1 pick
    b.append(head(20, "1 · Pick"))
    s, w, h = popup(20, 40, "photo.png", "PNG  ·  2.4 MB", lambda x, y: badge(x, y, "PNG", TILE),
                    ["WhatsApp", "Discord", "To JPG", "Under a size…"], hover="WhatsApp")
    b.append(s)
    # 2 working
    x, y = 385, 40
    b.append(head(x, "2 · Working"))
    b.append(card(x, y, 270, 112))
    b.append(badge(x + 12, y + 10, "↻", GO))
    b.append(f'<text x="{x + 55}" y="{y + 25}" font-size="12" font-weight="600" fill="#f2f2f7">Converting to MP4</text>'
             f'<text x="{x + 55}" y="{y + 40}" font-size="11" fill="#9d9db2">61%  ·  ~40s left</text>'
             f'<rect x="{x + 12}" y="{y + 58}" width="244" height="4" rx="2" fill="#ffffff" fill-opacity="0.09"/>'
             f'<rect x="{x + 12}" y="{y + 58}" width="149" height="4" rx="2" fill="{GO}"/>'
             f'<rect x="{x + 186}" y="{y + 72}" width="70" height="26" rx="7" fill="rgba(255,107,111,0.12)" stroke="rgba(255,107,111,0.45)"/>'
             f'<text x="{x + 221}" y="{y + 89}" text-anchor="middle" font-size="11" font-weight="600" fill="{STOP}">Cancel</text>')
    # 3 done
    x = 690
    b.append(head(x, "3 · Done"))
    b.append(card(x, y, 270, 112))
    b.append(badge(x + 12, y + 10, "✓", GO))
    b.append(f'<text x="{x + 55}" y="{y + 25}" font-size="12" font-weight="600" fill="#f2f2f7">Saved clip.mp4</text>'
             f'<text x="{x + 55}" y="{y + 40}" font-size="11" fill="#9d9db2">48.2 MB → 11.6 MB</text>'
             f'<rect x="{x + 12}" y="{y + 66}" width="116" height="26" rx="7" fill="rgba(255,255,255,0.07)" stroke="rgba(255,255,255,0.11)"/>'
             f'<text x="{x + 70}" y="{y + 83}" text-anchor="middle" font-size="11" font-weight="600" fill="#f2f2f7">Show in folder</text>'
             f'<rect x="{x + 136}" y="{y + 66}" width="94" height="26" rx="7" fill="rgba(255,255,255,0.07)" stroke="rgba(255,255,255,0.11)"/>'
             f'<text x="{x + 183}" y="{y + 83}" text-anchor="middle" font-size="11" font-weight="600" fill="#f2f2f7">Open file</text>')
    # 4 error
    x = 985
    b.append(head(x, "4 · Could not convert"))
    b.append(card(x, y, 215, 112))
    b.append(f'<rect x="{x + 12.5}" y="{y + 10.5}" width="33" height="33" rx="9" fill="#3a1c20" stroke="{STOP}" stroke-opacity="0.45"/>'
             f'<text x="{x + 29}" y="{y + 32}" text-anchor="middle" font-size="16" font-weight="700" fill="{STOP}">!</text>'
             f'<text x="{x + 55}" y="{y + 25}" font-size="12" font-weight="600" fill="{STOP}">Not converted</text>'
             f'<text x="{x + 55}" y="{y + 40}" font-size="11" fill="#9d9db2">The file may be damaged.</text>'
             f'<text x="{x + 12}" y="{y + 84}" font-size="11" fill="#9d9db2">Nothing half-made is left behind.</text>')
    return svg(W, H, "".join(b), "Popup states: pick, working, done, error (illustration)")


def mock_trim():
    W, H = 900, 260
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    x, y, w, h = 20, 20, 330, 190
    b.append(f'<rect x="{x + 4}" y="{y + 8}" width="{w}" height="{h}" rx="14" fill="#000" fill-opacity="0.18"/>'
             f'<rect x="{x + 1}" y="{y + 1}" width="{w - 2}" height="{h - 2}" rx="14" fill="#14141c" fill-opacity="0.98" stroke="#fff" stroke-opacity="0.14"/>')
    b.append(badge(x + 14, y + 12, "✂", BADGE["video"]))
    b.append(f'<text x="{x + 57}" y="{y + 27}" font-size="12" font-weight="600" fill="#f4f4f5">Trim  holiday.mp4</text>'
             f'<text x="{x + 57}" y="{y + 42}" font-size="11" fill="#9d9db2">Duration 2:14.40</text>')
    segs = [("Cut start", False), ("Cut end", False), ("Keep range", True)]
    sx = x + 14
    for t, on in segs:
        sw = tw(t, 11, False) + 18
        b.append(f'<rect x="{sx}" y="{y + 58}" width="{sw:.0f}" height="24" rx="6" fill="{"rgba(255,255,255,0.18)" if on else "rgba(255,255,255,0.05)"}" '
                 f'stroke="{"rgba(255,255,255,0.45)" if on else "rgba(255,255,255,0.12)"}"/><text x="{sx + sw / 2:.0f}" y="{y + 74}" text-anchor="middle" '
                 f'font-size="11" fill="{"#fff" if on else "#d4d4d8"}">{t}</text>')
        sx += sw + 4
    b.append(f'<text x="{x + 14}" y="{y + 108}" font-size="11" fill="#9d9db2">From</text>'
             f'<rect x="{x + 50}" y="{y + 93}" width="78" height="24" rx="6" fill="rgba(0,0,0,0.35)" stroke="rgba(255,255,255,0.45)"/>'
             f'<text x="{x + 58}" y="{y + 110}" font-size="12" fill="#f4f4f5">0:12</text>'
             f'<text x="{x + 136}" y="{y + 108}" font-size="11" fill="#9d9db2">to</text>'
             f'<rect x="{x + 154}" y="{y + 93}" width="78" height="24" rx="6" fill="rgba(0,0,0,0.35)" stroke="rgba(255,255,255,0.16)"/>'
             f'<text x="{x + 162}" y="{y + 110}" font-size="12" fill="#f4f4f5">1:05.5</text>'
             f'<rect x="{x + 14}" y="{y + 128}" width="13" height="13" rx="3" fill="none" stroke="#9d9db2"/>'
             f'<text x="{x + 34}" y="{y + 139}" font-size="11" fill="#d4d4d8">Precise (re-encode)</text>'
             f'<rect x="{x + 186}" y="{y + 152}" width="64" height="26" rx="7" fill="rgba(255,255,255,0.08)" stroke="rgba(255,255,255,0.14)"/>'
             f'<text x="{x + 218}" y="{y + 169}" text-anchor="middle" font-size="11" font-weight="600" fill="#f4f4f5">Cancel</text>'
             f'<rect x="{x + 256}" y="{y + 152}" width="58" height="26" rx="7" fill="#f2f2f4"/>'
             f'<text x="{x + 285}" y="{y + 169}" text-anchor="middle" font-size="11" font-weight="600" fill="#111114">Trim</text>')
    tx = 400
    rows = [("Cut start", "removes the first part, e.g. 5 or 0:05"), ("Cut end", "removes the last part"),
            ("Keep range", "keeps only From … to …, e.g. 0:12 to 1:05.5"),
            ("Times", "seconds (90), mm:ss (1:30) or hh:mm:ss (1:02:03)"),
            ("Precise", "off = instant, may start a little early; on = exact, slower"),
            ("Keys", "Enter = Trim, Esc = Cancel"), ("Result", "holiday (trimmed).mp4 next to the original")]
    for i, (k, v) in enumerate(rows):
        yy = 44 + i * 28
        b.append(f'<text x="{tx}" y="{yy}" font-size="13" font-weight="700" fill="#1c1c28">{escape(k)}</text>'
                 f'<text x="{tx + 96}" y="{yy}" font-size="13" fill="#1f2937">{escape(v)}</text>')
    return svg(W, H, "".join(b), "Trim panel (illustration)")


def mock_tray():
    W, H = 900, 400
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    # desktop + taskbar
    b.append(f'<rect x="20" y="20" width="420" height="360" rx="12" fill="#dbeafe"/>'
             f'<rect x="20" y="332" width="420" height="48" fill="#f3f4f6" stroke="#e5e7eb"/>'
             f'<path d="M20,332 H440 V368 a12,12 0 0 1 -12,12 H32 a12,12 0 0 1 -12,-12 Z" fill="#f3f4f6"/>')
    b.append(f'<text x="268" y="362" font-size="16" fill="#374151">^</text>'
             f'<rect x="258" y="342" width="26" height="28" rx="5" fill="none" stroke="#f59e0b" stroke-width="2.5"/>'
             f'<text x="300" y="362" font-size="13" fill="#374151">🔊  ENG</text>'
             f'<text x="372" y="352" font-size="11" fill="#374151">10:42</text><text x="364" y="366" font-size="11" fill="#374151">29-11</text>')
    # overflow flyout
    b.append(f'<rect x="200" y="252" width="144" height="74" rx="10" fill="#ffffff" stroke="#d1d5db"/>')
    icons = ["#9ca3af", ACCENT, "#9ca3af", "#9ca3af", "#9ca3af", "#9ca3af"]
    for i, c in enumerate(icons):
        ix, iy = 214 + (i % 4) * 32, 264 + (i // 4) * 30
        if c == ACCENT:
            b.append(f'<g transform="translate({ix} {iy}) scale(0.375)"><rect x="3" y="3" width="58" height="58" rx="15" fill="#1c1c20"/>'
                     '<path d="M14 25V18a4 4 0 0 1 4-4h7M39 14h7a4 4 0 0 1 4 4v7M50 39v7a4 4 0 0 1-4 4h-7M25 50h-7a4 4 0 0 1-4-4v-7" fill="none" stroke="#f2f2f4" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
                     '<path d="M32 20.5 L43 32 H37 V43.5 H27 V32 H21 Z" fill="#4fc29b" stroke="#4fc29b" stroke-width="3" stroke-linejoin="round"/></g>'
                     f'<circle cx="{ix + 11}" cy="{iy + 11}" r="17" fill="none" stroke="#f59e0b" stroke-width="2.5"/>')
        else:
            b.append(f'<rect x="{ix}" y="{iy}" width="22" height="22" rx="6" fill="{c}"/>')
    b.append(callout(60, 60, 1, "Click the ^ arrow by the clock"))
    b.append(callout(60, 96, 2, "Find the Recaster icon"))
    b.append(callout(60, 132, 3, "Right-click it for the menu"))
    b.append(f'<text x="42" y="176" font-size="12.5" fill="#1e3a8a">Tip: drag the icon down onto the taskbar</text>'
             f'<text x="42" y="194" font-size="12.5" fill="#1e3a8a">to keep it always visible.</text>')
    # menu
    mx, my = 480, 20
    items = [("Idle - hold Shift over a file", "dis"), None, ("Pause the Shift popup", "chk0"),
             ("Right-click menu (Convert to…)", "chk0"), ("Start with Windows", "chk1"), ("Settings…", ""), None,
             ("Help / Welcome…", ""), ("Guides & about  ›", ""), ("Open log folder", ""), None, ("Restart", ""), ("Quit", "")]
    hgt = sum(9 if it is None else 27 for it in items) + 10
    b.append(f'<rect x="{mx}" y="{my}" width="300" height="{hgt}" rx="6" fill="#1b1b26" stroke="rgba(255,255,255,0.12)"/>')
    yy = my + 6
    for it in items:
        if it is None:
            b.append(f'<rect x="{mx + 8}" y="{yy + 4}" width="284" height="1" fill="#3f3f46"/>')
            yy += 9
            continue
        t, kind = it
        col = "#9d9db2" if kind == "dis" else "#f4f4f5"
        if t.startswith("Help"):
            b.append(f'<rect x="{mx + 5}" y="{yy}" width="290" height="25" rx="5" fill="#ffffff" fill-opacity="0.12"/>')
        if kind.startswith("chk"):
            b.append(f'<rect x="{mx + 12}" y="{yy + 6}" width="13" height="13" rx="3" fill="{"#4fc29b" if kind == "chk1" else "none"}" stroke="#9d9db2"/>')
            if kind == "chk1":
                b.append(f'<path d="M{mx + 15},{yy + 12} l3,3 l5,-6" fill="none" stroke="#fff" stroke-width="1.8"/>')
        b.append(f'<text x="{mx + 34}" y="{yy + 17}" font-size="12.5" fill="{col}">{escape(t)}</text>')
        yy += 27
    b.append(f'<text x="{mx + 310}" y="{my + 108}" font-size="12" fill="#475569">on/off</text>'
             f'<text x="{mx + 310}" y="{my + 216}" font-size="12" fill="#475569">guides,</text>'
             f'<text x="{mx + 310}" y="{my + 232}" font-size="12" fill="#475569">about,</text>'
             f'<text x="{mx + 310}" y="{my + 248}" font-size="12" fill="#475569">updates</text>')
    return svg(W, H, "".join(b), "Finding the tray icon and its menu (illustration)")


def mock_multi():
    W, H = 900, 360
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>', explorer(20, 20, 520, 290, "Pictures", "This PC › Pictures")]
    files = [("JPG", "#0d9488", "beach.jpg", True), ("PNG", "#0d9488", "cat.png", True), ("HEIC", "#0d9488", "IMG_7.heic", True),
             ("MP4", "#475569", "clip.mp4", False)]
    for i, (ext, col, name, sel) in enumerate(files):
        b.append(file_icon(180 + i * 88, 120, ext, col, name, selected=sel))
    s, w, h = popup(560, 50, "3 files selected", "HEIC · JPG · PNG", lambda x, y: badge(x, y, "3", TILE),
                    ["WEBP", "PDF", "GIF"], tab="Convert", hover="WEBP")
    b.append(s)
    b.append(cursor(232, 146))
    b.append(f'<text x="560" y="262" font-size="12.5" fill="#475569">Only formats that every selected</text>'
             f'<text x="560" y="280" font-size="12.5" fill="#475569">file supports are offered. One click</text>'
             f'<text x="560" y="298" font-size="12.5" fill="#475569">converts all of them ("3/3").</text>')
    return svg(W, H, "".join(b), "Converting several selected files at once (illustration)")


def mock_rightclick():
    W, H = 900, 300
    b = [f'<rect width="{W}" height="{H}" fill="#ffffff"/>']
    mx, my = 40, 30
    items = ["Open", "Open with  ›", "Share", "Copy as path", "Convert to…  ›", "Properties"]
    b.append(f'<rect x="{mx}" y="{my}" width="230" height="{len(items) * 30 + 12}" rx="8" fill="#f9fafb" stroke="#d1d5db"/>')
    for i, t in enumerate(items):
        yy = my + 6 + i * 30
        if t.startswith("Convert"):
            b.append(f'<rect x="{mx + 4}" y="{yy}" width="222" height="28" rx="5" fill="#e5e7eb"/>'
                     f'<rect x="{mx + 12}" y="{yy + 6}" width="16" height="16" rx="4" fill="{ACCENT}"/>'
                     f'<text x="{mx + 20}" y="{yy + 19}" text-anchor="middle" font-size="11" font-weight="700" fill="#fff">⇄</text>')
        b.append(f'<text x="{mx + 36}" y="{yy + 19}" font-size="13" fill="#111827">{t}</text>')
    sx, sy = mx + 232, my + 6 + 4 * 30 - 6
    subs = ["PNG", "WEBP", "PDF", "GIF", "BMP", "—", "Trim…"]
    b.append(f'<rect x="{sx}" y="{sy}" width="120" height="{len(subs) * 26 + 6}" rx="8" fill="#f9fafb" stroke="#d1d5db"/>')
    for i, t in enumerate(subs):
        yy = sy + 4 + i * 26
        if t == "—":
            b.append(f'<rect x="{sx + 8}" y="{yy + 12}" width="104" height="1" fill="#d1d5db"/>')
            continue
        if i == 0:
            b.append(f'<rect x="{sx + 4}" y="{yy}" width="112" height="24" rx="5" fill="#e5e7eb"/>')
        b.append(f'<text x="{sx + 16}" y="{yy + 17}" font-size="13" fill="#111827">{t}</text>')
    b.append(f'<text x="440" y="60" font-size="14" font-weight="700" fill="#1c1c28">Optional: the right-click menu</text>'
             f'<text x="440" y="86" font-size="12.5" fill="#475569">Turn it on in the Welcome window or the tray menu.</text>'
             f'<text x="440" y="106" font-size="12.5" fill="#475569">On Windows 11, right-click a file, choose</text>'
             f'<text x="440" y="126" font-size="12.5" fill="#475569">"Show more options", then "Convert to…".</text>'
             f'<text x="440" y="156" font-size="12.5" fill="#475569">Works with many selected files too: they are</text>'
             f'<text x="440" y="176" font-size="12.5" fill="#475569">grouped into one batch. "Trim…" (videos and</text>'
             f'<text x="440" y="196" font-size="12.5" fill="#475569">audio only) opens the Trim panel.</text>')
    return svg(W, H, "".join(b), "The optional right-click Convert to… menu (illustration)")


def hero():
    W, H = 1280, 340
    b = [f'<rect width="{W}" height="{H}" rx="24" fill="#1c1c20"/>',
         f'<rect x="72" y="{H - 34}" width="180" height="6" rx="3" fill="{GO}"/>',
         '<circle cx="1180" cy="40" r="160" fill="#fff" fill-opacity="0.04"/>',
         '<g transform="translate(66 70) scale(1.5)"><rect x="3" y="3" width="58" height="58" rx="15" fill="#2a2a30"/>'
         '<rect x="3.8" y="3.8" width="56.4" height="56.4" rx="14.2" fill="none" stroke="#fff" stroke-opacity=".28" stroke-width="1.6"/>'
         '<path d="M14 25V18a4 4 0 0 1 4-4h7M39 14h7a4 4 0 0 1 4 4v7M50 39v7a4 4 0 0 1-4 4h-7M25 50h-7a4 4 0 0 1-4-4v-7" fill="none" stroke="#f2f2f4" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>'
         '<path d="M32 20.5 L43 32 H37 V43.5 H27 V32 H21 Z" fill="#4fc29b" stroke="#4fc29b" stroke-width="3" stroke-linejoin="round"/></g>',
         '<text x="186" y="128" font-size="58" font-weight="800" fill="#ffffff">Recaster</text>',
         '<text x="188" y="166" font-size="22" fill="#d6d6ea">Hold Shift over a file. Convert, share, edit.</text>']
    for i, t in enumerate(("Images", "Video", "Audio", "PDF", "Office", "Offline")):
        x = 72 + i * 118
        b.append(f'<rect x="{x}" y="214" width="108" height="34" rx="17" fill="#ffffff" fill-opacity="0.07" stroke="#ffffff" stroke-opacity="0.28"/>'
                 f'<text x="{x + 54}" y="236" text-anchor="middle" font-size="15" font-weight="700" fill="#f2f2f4">{t}</text>')
    b.append('<text x="72" y="300" font-size="17" fill="#c9c9d9">Free Windows tray app · runs 100% on your PC · no account, no upload, no telemetry</text>')
    s, w, h = popup(880, 78, "holiday.mp4", "MP4  ·  48.2 MB", lambda x, y: badge(x, y, "MP4", TILE),
                    VIDEO_TOP, hover="Discord")
    b.append(s)
    b.append(cursor(866, 62, 1.2))
    return svg(W, H, "".join(b), "Recaster: hold Shift over a file, pick a format, done")


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, fn in (("mock-hover", mock_hover), ("mock-states", mock_states), ("mock-trim", mock_trim),
                     ("mock-tray", mock_tray), ("mock-multiselect", mock_multi), ("mock-rightclick", mock_rightclick),
                     ("hero", hero)):
        with open(os.path.join(OUT, name + ".svg"), "w", encoding="utf-8") as f:
            f.write(fn())
        print("wrote docs/assets/%s.svg" % name)


if __name__ == "__main__":
    main()
