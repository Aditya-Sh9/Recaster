"""Build the two guides: docs/src/*.html + diagrams -> self-contained docs/html/*.html -> docs/*.pdf.

* Settings and format tables are GENERATED from the code (prefs.DEFAULTS/LIMITS, ui.SETTINGS_TEXT,
  engine routing), so the docs cannot drift from the app.
* PDFs are printed by a local headless Chromium browser (Microsoft Edge or Google Chrome); nothing is
  downloaded. The table of contents gets real page numbers in a second pass (read back with pypdfium2).

Usage:  python tools/build_docs.py            (needs Edge or Chrome, PySide6, pypdfium2)
"""
import html
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
DOCS = os.path.join(ROOT, "docs")
SRC = os.path.join(DOCS, "src")
OUT_HTML = os.path.join(DOCS, "html")

import common  # noqa: E402
import engine  # noqa: E402
import prefs  # noqa: E402

# Measured on the built exe (tools/benchmark.py --idle).
EXE_RSS = "73 MB working set"

GUIDES = [("friendly.html", "Recaster-Friendly-Guide", "Friendly guide"),
          ("technical.html", "Recaster-Technical-Guide", "Technical guide")]


# ------------------------------------------------------------------ settings (generated)
# Extra documentation per setting. The label + tooltip come from ui.SETTINGS_TEXT (what the user sees).
SETTING_DOCS = {
    "hover_enabled": dict(plain="The main switch. On: holding Shift over a file shows the popup. Off: Recaster "
                                "stays in the tray and does nothing on Shift (the right-click menu still works).",
                          risk="None.", rec="On. Use tray > Pause the Shift popup when you want a break."),
    "thumbnails": dict(plain="Shows a tiny picture of the image in the popup instead of a coloured badge.",
                       risk="To make the preview, the picture file is read as soon as you hover it (only JPG, PNG, "
                            "WEBP, BMP under 40 MB). Videos and GIFs are never read for a preview.",
                       rec="On. Turn it off on very slow PCs, or if you often hover untrusted downloads."),
    "trim_precise": dict(plain="Chooses the starting position of the Precise checkbox in the Trim panel.",
                         risk="None. Precise is slower and re-encodes the video (tiny quality loss).",
                         rec="Off. Tick Precise in the panel when an exact cut matters."),
    "after_convert": dict(plain="What happens to the original file after a successful format conversion: keep it, or move it to the Recycle Bin (restorable).",
                          risk="Low. The original goes to the Recycle Bin, not deleted for good, and only after the new file exists. If the new file left something out, such as subtitles, the original stays. Never applies to Trim, Compress, Resize or audio extraction.",
                          rec="Keep it."),
    "notify": dict(plain="When Windows notifications (toasts) appear after a job.",
                   risk="None.", rec="Smart."),
    "update_check": dict(plain="Tells you when there is a new version, with a short list of what changed. You decide whether to download it.",
                         risk="Low. Reads one small file from Recaster's website once a day. The site sees your IP address, like any "
                              "website; nothing about you or your files is sent.",
                         rec="On, if you want to hear about fixes."),
    "image_workers": dict(plain="How many picture/PDF/Pandoc jobs run side by side in a batch.",
                          risk="Higher values use more memory and CPU while a batch runs.",
                          rec="Leave the default (up to 4). Lower it to 1-2 on older laptops."),
    "video_workers": dict(plain="How many video/audio jobs run side by side.",
                          risk="2 can overload weaker PCs; NVIDIA cards allow only a few encodes at once.",
                          rec="1."),
    "compress_crf": dict(plain="How hard the Compress action squeezes a video. Lower number = better picture and "
                               "bigger file.",
                         risk="Very high values (33-35) look visibly soft.",
                         rec="28 for sharing; 23 if quality matters more than size."),
}
OTHER_SETTINGS = [
    ("Start with Windows", "Tray menu, Welcome window, Setup", "On (Setup), asked on first run (portable)",
     "Starts Recaster when you sign in, so the Shift popup always works. Stored as one value under "
     "HKCU\\...\\CurrentVersion\\Run.", "None. Turning it off just means you start the app yourself.", "On"),
    ("Right-click menu (Convert to…)", "Tray menu, Welcome window", "Off",
     "Adds a classic \"Convert to…\" submenu to files' right-click menu (Windows 11: Show more options). "
     "Written under HKCU\\Software\\Classes\\SystemFileAssociations only.", "None. Removable at any time.",
     "Optional"),
    ("Pause the Shift popup", "Tray menu", "Not paused", "The same switch as \"Show the popup when I hold Shift\".",
     "None.", "-"),
    ("Install document formats (Pandoc)", "Settings", "Not installed",
     "Asks first, then installs Pandoc with Windows Package Manager (winget) for your user. Adds Markdown, HTML, "
     "EPUB, ODT, RTF conversions and PDF → DOCX.",
     "Downloads ~35 MB from the official winget catalogue (by winget, not by Recaster).", "Only if you need them"),
    ("RECASTER_DEBUG=1", "Environment variable (advanced)", "Not set",
     "Logs every step, including full file paths, to hc.log.", "The log then contains your file names.",
     "Only while troubleshooting"),
]


def _default_text(key):
    v = prefs.DEFAULTS[key]
    if key == "image_workers":
        return "up to 4 (number of CPU cores, max 4)"
    if key == "notify":
        return "Smart"
    if isinstance(v, bool):
        return "On" if v else "Off"
    return str(v)


def _range_text(key):
    if key in prefs.LIMITS:
        lo, hi = prefs.LIMITS[key]
        if key == "image_workers":
            return "1 to number of cores (max 8)"
        return f"{lo} to {hi}"
    if key == "notify":
        return "Smart / Always / Never"
    return "On / Off"


def settings_rows():
    import ui
    assert set(SETTING_DOCS) == set(prefs.DEFAULTS) == set(ui.SETTINGS_TEXT), "settings docs out of sync"
    order = ["hover_enabled", "thumbnails", "notify", "after_convert", "update_check", "trim_precise", "compress_crf", "image_workers", "video_workers"]
    for k in order:
        label, tip = ui.SETTINGS_TEXT[k]
        d = SETTING_DOCS[k]
        yield k, label, tip, _default_text(k), _range_text(k), d


def settings_cards_friendly():
    rows = []
    for k, label, tip, default, rng, d in settings_rows():
        short_default = "up to 4" if k == "image_workers" else default
        rows.append(f"<tr><td class='k' style='white-space:normal'>{html.escape(label)}</td>"
                    f"<td>{html.escape(d['plain'])}</td>"
                    f"<td><span class='badge b-acc'>{html.escape(short_default)}</span></td>"
                    f"<td class='rec-cell'>{html.escape(d['rec'])}</td></tr>")
    return ("<table class='settings' style='table-layout:fixed'><colgroup><col style='width:25%'><col style='width:38%'>"
            "<col style='width:15%'><col style='width:22%'></colgroup><thead><tr><th>Setting (as in the app)</th>"
            "<th>What it means</th><th>Default</th><th>We recommend</th></tr></thead><tbody>" + "".join(rows) +
            "</tbody></table>")


def settings_table_tech():
    rows = []
    for k, label, tip, default, rng, d in settings_rows():
        rows.append(f"<tr><td><code>{k}</code><br><span class='small muted'>{html.escape(label)}</span></td>"
                    f"<td>{html.escape(default)}</td><td>{html.escape(rng)}</td>"
                    f"<td>{html.escape(tip)}</td><td>{html.escape(d['risk'])}</td><td>{html.escape(d['rec'])}</td></tr>")
    return ("<table><thead><tr><th>Key / label</th><th>Default</th><th>Range</th><th>Effect</th><th>Risk</th>"
            "<th>Recommendation</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


def other_settings_table():
    rows = "".join(f"<tr><td class='k'>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td>"
                   f"<td>{html.escape(d)}</td><td>{html.escape(e)}</td><td>{html.escape(f)}</td></tr>"
                   for a, b, c, d, e, f in OTHER_SETTINGS)
    return ("<table><thead><tr><th>Option</th><th>Where</th><th>Default</th><th>What it does</th><th>Risk</th>"
            "<th>Recommended</th></tr></thead><tbody>" + rows + "</tbody></table>")


# ------------------------------------------------------------------ routing table (generated from engine)
CAT_BADGE = {"image": "b-image", "video": "b-video", "audio": "b-audio", "pdf": "b-pdf", "data": "b-data",
             "doc": "b-doc", "action": "b-act"}


def _targets(ext, office, pandoc):
    saved = (engine.HAS_WORD, engine.HAS_EXCEL, engine.HAS_PPT, engine.HAS_HEIF, engine._BASE, engine.pandoc,
             engine.pdf_engine)
    try:
        engine.HAS_WORD = engine.HAS_EXCEL = engine.HAS_PPT = office
        engine.HAS_HEIF = True
        engine._BASE = engine._base_targets()
        engine.pandoc = (lambda: "pandoc.exe") if pandoc else (lambda: None)
        engine.pdf_engine = lambda: None
        return engine.targets_for(ext)
    finally:
        (engine.HAS_WORD, engine.HAS_EXCEL, engine.HAS_PPT, engine.HAS_HEIF, engine._BASE, engine.pandoc,
         engine.pdf_engine) = saved


def _family(ext, t):
    if ext in engine.VIDEO | engine.AUDIO or (ext == "gif" and t in ("png", "webp", "mp4", "webm", "mkv", "mov")):
        return "FFmpeg"
    if ext in engine.IMAGE:
        return "Pillow"
    if ext == "pdf":
        return "pypdfium2 → Pandoc" if t == "docx" else "pypdfium2"
    if ext in engine.DOC_PPT:
        return "PowerPoint"
    if ext in engine.DOC_XLS:
        return "Excel"
    if ext in engine.DOC_WORD | {"txt"} and t in engine.WORD_SAVE:
        return "Word"
    if t == "pdf":
        return "Pandoc → Word"
    return "Pandoc"


def _chips(ts):
    return " ".join(f'<span class="badge {CAT_BADGE[engine.category(t)]}">{t.upper()}</span>' for t in ts) or "-"


def routes_table():
    exts = sorted(set(engine._base_targets()) | set(engine.PANDOC_IN) | {"heic", "heif", "txt", "csv", "xls", "xlsx",
                                                                         "ppt", "pptx", "doc", "docx", "rtf", "odt"})
    groups = {}
    for e in exts:
        base = _targets(e, False, False)
        off = _targets(e, True, False)
        full = _targets(e, True, True)
        office = [t for t in off if t not in base]
        pand = [t for t in full if t not in off]
        if not (base or office or pand):
            continue
        fam = sorted({_family(e, t) for t in full})
        key = (tuple(base), tuple(office), tuple(pand), tuple(fam))
        groups.setdefault(key, []).append(e)
    rows = []
    for (base, office, pand, fam), es in sorted(groups.items(), key=lambda kv: (engine.category(kv[1][0]), kv[1][0])):
        cat = engine.category(es[0])
        rows.append(f"<tr><td><span class='badge {CAT_BADGE.get(cat, 'b-doc')}'>{' '.join(x.upper() for x in es)}</span></td>"
                    f"<td>{_chips(base)}</td><td>{_chips(office)}</td><td>{_chips(pand)}</td>"
                    f"<td class='small'>{html.escape(', '.join(fam))}</td></tr>")
    return ("<table><thead><tr><th>From</th><th>Always</th><th>+ with Microsoft Office</th><th>+ with Pandoc</th>"
            "<th>Engine</th></tr></thead><tbody>" + "".join(rows) + "</tbody></table>")


def actions_table():
    rows = [("a:trim", "Video + audio", "Stream copy (instant) or Precise re-encode", "name (trimmed).ext"),
            ("a:audio", "Video", "libmp3lame VBR q2", "name.mp3"),
            ("a:compress", "Video", "x264 CRF (setting) or NVENC CQ = CRF+2, AAC 128k", "name (compressed).mp4"),
            ("a:wa", "Video, audio, image, PDF", "video ≤63 MB; image ≤1600 px JPEG; PDF copied", "name (WhatsApp).ext"),
            ("a:discord", "Video, audio, image, PDF", "bitrate or quality chosen to stay under 19 MB", "name (Discord).ext"),
            ("a:email", "Video, audio, image, PDF", "under 18 MB (images under 1 MB)", "name (email).ext"),
            ("a:twitter", "Video, image", "720p video; image ≤1600 px", "name (Twitter).ext"),
            ("a:square", "Image", "centre crop to 1080 × 1080", "name (square).jpg"),
            ("a:web", "Image", "WebP quality 80, ≤1920 px", "name (web).webp"),
            ("a:size", "Video, audio, image, PDF", "your size: quality, then pixels or bitrate are lowered", "name (under N).ext"),
            ("a:strip", "Video, audio, image, PDF", "JPEG and media: no re-encode", "name (no metadata).ext"),
            ("a:rotr", "Video, image, PDF", "right, left or 180°", "name (rotated).ext"),
            ("a:r50", "Image", "75%, 50% or 25%", "name (50%).ext"),
            ("a:small", "PDF", "pictures re-saved at ≤1600 px, text untouched", "name (compressed).pdf"),
            ("a:pages", "PDF", "copies the pages you type", "name (pages).pdf"),
            ("a:split", "PDF", "one file per page", "folder"),
            ("a:1080", "Video", "scale to ≤1080 lines, never upscales", "name (1080p).mp4"),
            ("a:720", "Video", "≤720 lines", "name (720p).mp4"),
            ("a:480", "Video", "≤480 lines", "name (480p).mp4")]
    return ("<table><thead><tr><th>Action</th><th>For</th><th>How</th><th>Output</th></tr></thead><tbody>" +
            "".join(f"<tr><td class='k'><code>{a}</code> {html.escape(engine.label(a))}</td><td>{f}</td>"
                    f"<td>{html.escape(h)}</td><td><code>{html.escape(o)}</code></td></tr>" for a, f, h, o in rows)
            + "</tbody></table>")


# ------------------------------------------------------------------ templating
def inline_svg(rel):
    with open(os.path.join(DOCS, rel), encoding="utf-8") as f:
        s = f.read()
    s = re.sub(r"<\?xml[^>]*\?>", "", s).strip()
    # Several SVGs are inlined into one HTML page: give each its own CSS class namespace so that e.g. ".st"
    # in one diagram can't restyle another.
    pfx = re.sub(r"[^a-z0-9]", "", os.path.splitext(os.path.basename(rel))[0].lower())[:10] + "-"
    m = re.search(r"<style>(.*?)</style>", s, flags=re.S)
    if m:
        names = set(re.findall(r"\.([A-Za-z_][\w-]*)\s*[{,]", m.group(1)))
        css = re.sub(r"\.([A-Za-z_][\w-]*)(?=\s*[{,])", lambda k: "." + pfx + k.group(1)
                     if k.group(1) in names else k.group(0), m.group(1))
        s = s[:m.start(1)] + css + s[m.end(1):]
        s = re.sub(r'class="([^"]+)"', lambda k: 'class="%s"' % " ".join(
            pfx + c if c in names else c for c in k.group(1).split()), s)
    return s


def render(src_name, doc_title, toc_pages=None):
    with open(os.path.join(SRC, src_name), encoding="utf-8") as f:
        s = f.read()
    with open(os.path.join(SRC, "guide.css"), encoding="utf-8") as f:
        css = f.read()
    css += '\n@page { @top-right { content: "%s · v%s"; } }\n' % (doc_title, common.VERSION)
    s = s.replace('<link rel="stylesheet" href="guide.css">', "<style>\n" + css + "\n</style>")
    s = re.sub(r"\{\{SVG:([^}]+)\}\}", lambda m: inline_svg(m.group(1)), s)
    reps = {"{{VERSION}}": common.VERSION, "{{REPO_URL}}": common.REPO_URL, "{{RELEASES_URL}}": common.RELEASES_URL,
            "{{SETTINGS_CARDS}}": settings_cards_friendly(), "{{SETTINGS_TABLE}}": settings_table_tech(),
            "{{OTHER_SETTINGS}}": other_settings_table(), "{{ROUTES_TABLE}}": routes_table(),
            "{{ACTIONS_TABLE}}": actions_table(), "{{COPYRIGHT}}": html.escape(common.COPYRIGHT),
            "{{EXE_RSS}}": html.escape(EXE_RSS)}
    for k, v in reps.items():
        s = s.replace(k, v)
    # table of contents from <section class="chapter" id=.. data-toc=".." data-sub="..">
    entries = re.findall(r'<section class="chapter[^"]*" id="([^"]+)" data-toc="([^"]+)"(?: data-sub="([^"]*)")?', s)
    lis = []
    for i, (sid, title, sub) in enumerate(entries, 1):
        page = (toc_pages or {}).get(sid, "")
        lis.append(f'<li><span class="n">{i}</span><span class="t"><a href="#{sid}">{html.escape(title)}</a>'
                   f'{"<small>" + html.escape(sub) + "</small>" if sub else ""}</span><span class="p">{page}</span></li>')
    s = s.replace("{{TOC}}", '<ol class="toc">' + "".join(lis) + "</ol>")
    left = re.findall(r"\{\{[A-Z_]+(?::[^}]*)?\}\}", s)
    if left:
        raise SystemExit("unreplaced placeholders: %s" % left)
    return s, entries


def find_browser():
    for p in (os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
              os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
              os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
              os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")):
        if os.path.isfile(p):
            return p
    raise SystemExit("Microsoft Edge or Google Chrome is needed to print the PDFs")


def print_pdf(browser, html_path, pdf_path):
    prof = tempfile.mkdtemp(prefix="hc-docs-")
    try:
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--no-first-run",
                        "--disable-extensions", "--generate-pdf-document-outline", f"--user-data-dir={prof}",
                        f"--print-to-pdf={pdf_path}", "file:///" + html_path.replace(os.sep, "/")],
                       check=True, capture_output=True, timeout=180)
    finally:
        shutil.rmtree(prof, ignore_errors=True)


def heading_pages(pdf_path, entries):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(pdf_path)
    try:
        texts = []
        for i in range(len(doc)):
            tp = doc[i].get_textpage()
            texts.append(" ".join(tp.get_text_range().split()))
            tp.close()
    finally:
        doc.close()
    pages = {}
    for sid, title, _ in entries:
        needle = " ".join(html.unescape(title).split())
        num = str([e[0] for e in entries].index(sid) + 1)
        for i in range(2, len(texts)):  # skip cover + contents; the chapter heading reads "<n> <title>"
            if (num + " " + needle) in texts[i]:
                pages[sid] = i + 1
                break
    return pages, len(texts)


def main():
    os.makedirs(OUT_HTML, exist_ok=True)
    browser = find_browser()
    for src, name, title in GUIDES:
        out_html = os.path.join(OUT_HTML, name + ".html")
        out_pdf = os.path.join(DOCS, name + ".pdf")
        s, entries = render(src, title)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(s)
        print_pdf(browser, out_html, out_pdf)
        pages, n = heading_pages(out_pdf, entries)
        s, _ = render(src, title, pages)
        with open(out_html, "w", encoding="utf-8") as f:
            f.write(s)
        print_pdf(browser, out_html, out_pdf)
        missing = [t for sid, t, _ in entries if sid not in pages]
        print(f"{name}.pdf: {n} pages, {os.path.getsize(out_pdf) / 1024:.0f} KB"
              + (f"  (TOC entries not found: {missing})" if missing else ""))


if __name__ == "__main__":
    main()
