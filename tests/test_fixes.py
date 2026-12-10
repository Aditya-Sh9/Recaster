"""One or more tests for each problem found in the 1.1.0 audit. Real conversions on files generated in a temp
folder; the Office ones are skipped where Office isn't installed."""
import http.server
import io
import json
import os
import subprocess
import sys
import threading
import time
import zipfile

import pytest

import engine
import extras
import jobs
import locate
import offline
import sheets
import ui

PIL = pytest.importorskip("PIL")
pytest.importorskip("pypdfium2")
from PIL import Image, ImageDraw  # noqa: E402
import pypdfium2 as pdfium  # noqa: E402

HAS_FFMPEG = bool(engine.find_exe("ffmpeg") and engine.find_exe("ffprobe"))
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not installed")
needs_pandoc = pytest.mark.skipif(not engine.pandoc(), reason="pandoc not installed")
needs_excel = pytest.mark.skipif(not engine.HAS_EXCEL, reason="Excel not installed")
needs_word = pytest.mark.skipif(not engine.HAS_WORD, reason="Word not installed")
needs_md_pdf = pytest.mark.skipif(not (engine.pandoc() and (engine.HAS_WORD or engine.pdf_engine())),
                                  reason="no way to make a PDF from Markdown here")


def names(folder):
    return sorted(os.listdir(folder))


def ffmpeg(*args):
    subprocess.run([engine.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def pdf_text(path):
    doc = pdfium.PdfDocument(path)
    try:
        return "".join(doc[i].get_textpage().get_text_range() for i in range(len(doc)))
    finally:
        doc.close()


def blank_pdf(path, pages):
    doc = pdfium.PdfDocument.new()
    for _ in range(pages):
        doc.new_page(72, 72).close()
    doc.save(str(path))
    doc.close()


def zip_bytes(path, ending):
    with zipfile.ZipFile(path) as z:
        return [n for n in z.namelist() if n.lower().endswith(ending)]


@pytest.fixture
def web():
    """A server on this PC that records every request. A conversion must never reach it."""
    hits = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"FETCHED")

        do_HEAD = do_OPTIONS = do_PROPFIND = do_GET

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", hits
    srv.shutdown()
    srv.server_close()


# ---------------- 1. a "%d" in the name must not overwrite other files ----------------
@pytest.mark.parametrize("target", ["png", "webp"])
@pytest.mark.parametrize("name", ["clip%d.gif", "clip%03d.gif"])
def test_percent_in_name_overwrites_nothing(tmp_path, name, target):
    frames = [Image.new("RGB", (64, 64), c) for c in ("red", "blue")]
    frames[0].save(tmp_path / name, save_all=True, append_images=frames[1:])
    for other in ("clip1", "clip001"):
        (tmp_path / f"{other}.{target}").write_bytes(b"mine")
    out = engine.convert(str(tmp_path / name), target)[0]
    assert os.path.basename(out) == name[:-3] + target
    assert (tmp_path / f"clip1.{target}").read_bytes() == b"mine"
    assert (tmp_path / f"clip001.{target}").read_bytes() == b"mine"


# ---------------- 2. hidden extensions: never pick a namesake ----------------
def test_hover_refuses_to_guess_between_namesakes(tmp_path):
    for n in ("holiday.docx", "holiday.pdf", "single.png", "notes", "notes.pdf"):
        (tmp_path / n).write_bytes(b"x")
    d = str(tmp_path)
    assert locate.Locator._match(d, "holiday", hidden=True) is None
    assert locate.Locator._match(d, "notes", hidden=True) is None
    assert locate.Locator._match(d, "single", hidden=True) == str(tmp_path / "single.png")
    assert locate.Locator._match(d, "holiday.pdf", hidden=False) == str(tmp_path / "holiday.pdf")
    assert locate.Locator._match(d, "notes", hidden=False) == str(tmp_path / "notes")


def test_hover_uses_the_item_number_to_pick_the_right_namesake(tmp_path, monkeypatch):
    for n in ("holiday.docx", "holiday.pdf"):
        (tmp_path / n).write_bytes(b"x")
    view = [str(tmp_path / "holiday.docx"), str(tmp_path / "holiday.pdf")]
    monkeypatch.setattr(locate, "view_item_path", lambda w, i: view[i])
    monkeypatch.setattr(locate, "extensions_hidden", lambda: True)
    loc = locate.Locator.__new__(locate.Locator)
    window = object()
    loc.folders_for = lambda hwnd, cls, refresh=False: [(str(tmp_path), window)]
    assert loc.path_for(1, "CabinetWClass", "holiday", 1) == (view[1], window)
    assert loc.path_for(1, "CabinetWClass", "holiday", 0) == (view[0], window)
    assert loc.path_for(1, "CabinetWClass", "holiday", None) == (None, None)   # unsure: show nothing


# ---------------- 3. a document can't read other files on the PC ----------------
def test_latex_is_never_used():
    exe = engine.pdf_engine()
    assert exe is None or os.path.basename(exe).lower() == "typst.exe"


@needs_md_pdf
def test_markdown_cannot_pull_a_private_file_into_the_pdf(tmp_path):
    secret = tmp_path / "vault" / "passwords.txt"
    secret.parent.mkdir()
    secret.write_text("TOPSECRET hunter2")
    p = str(secret).replace("\\", "/")
    src = tmp_path / "readme.md"
    src.write_text("# Notes\n\nHello.\n\n\\input{%s}\n\n```{=latex}\n\\input{%s}\n```\n\n"
                   "```{=openxml}\n<w:p><w:fldSimple w:instr=\"INCLUDETEXT %s\"/></w:p>\n```\n\n![x](%s)\n" % (p, p, p, p))
    text = pdf_text(engine.convert(str(src), "pdf")[0])
    assert "Hello" in text and "TOPSECRET" not in text.replace("\r\n", " ").split("INCLUDETEXT")[0]
    assert "hunter2" not in text


# ---------------- 4. nothing goes online ----------------
@needs_pandoc
@pytest.mark.parametrize("name", ["a.md", "a.html"])
def test_documents_with_web_pictures_stay_offline(tmp_path, web, name):
    url, hits = web
    body = f"# t\n\n![x]({url}/p.png)\n" if name.endswith("md") else f"<h1>t</h1><img src='{url}/p.png'>"
    (tmp_path / name).write_text(body)
    for target in engine.targets_for(name.split(".")[1]):
        engine.convert(str(tmp_path / name), target)
    assert hits == []


def linked_docx(tmp_path, url):
    """A Word file whose picture is a link to a web address."""
    Image.new("RGB", (40, 40), "red").save(tmp_path / "p.png")
    (tmp_path / "m.md").write_text("hello\n\n![x](p.png)\n")
    base = engine.convert(str(tmp_path / "m.md"), "docx")[0]
    out = tmp_path / "linked.docx"
    with zipfile.ZipFile(base) as zin, zipfile.ZipFile(out, "w") as zout:
        for n in zin.namelist():
            data = zin.read(n)
            if n == "word/_rels/document.xml.rels":
                import re
                data = re.sub(rb'Target="media/[^"]+"', f'Target="{url}/word.png" TargetMode="External"'.encode(), data)
            if n == "word/document.xml":
                data = data.replace(b"r:embed=", b"r:link=")
            zout.writestr(n, data)
    return out


@needs_word
@needs_pandoc
def test_word_file_with_a_linked_picture_stays_offline(tmp_path, web):
    url, hits = web
    src = linked_docx(tmp_path, url)
    for target in ("pdf", "txt", "odt", "rtf"):
        tok = engine.CancelToken()
        out = engine.convert(str(src), target, token=tok)[0]
        assert os.path.getsize(out) > 0 and tok.notes
    assert hits == []


@needs_word
def test_web_page_renamed_to_doc_is_refused(tmp_path, web):
    url, hits = web
    (tmp_path / "fake.doc").write_text(f"<html><body><img src='{url}/x.png'></body></html>")
    with pytest.raises(engine.BadInput):
        engine.convert(str(tmp_path / "fake.doc"), "pdf")
    assert hits == [] and names(tmp_path) == ["fake.doc"]


@needs_excel
def test_csv_web_formula_is_kept_as_text(tmp_path, web):
    url, hits = web
    (tmp_path / "s.csv").write_text(f'a,b\n1,"=WEBSERVICE(""{url}/csv"")"\n2,=1+1\n')
    text = pdf_text(engine.convert(str(tmp_path / "s.csv"), "pdf")[0])
    engine.convert(str(tmp_path / "s.csv"), "xlsx")
    assert hits == [] and "FETCHED" not in text and "=1+1" in text


def make_workbook(path, sheets_):
    """sheets_: [(name, [cell values or '=formulas' in column A])]"""
    import pythoncom
    import win32com.client as wc
    pythoncom.CoInitialize()
    x = wc.DispatchEx("Excel.Application")
    try:
        x.DisplayAlerts = False
        wb = x.Workbooks.Add()
        while wb.Worksheets.Count < len(sheets_):
            wb.Worksheets.Add(After=wb.Worksheets(wb.Worksheets.Count))
        for i, (name, values) in enumerate(sheets_, 1):
            ws = wb.Worksheets(i)
            ws.Name = name
            for row, v in enumerate(values, 1):
                ws.Cells(row, 1).Formula = v
        wb.Worksheets(1).Activate()
        wb.SaveAs(str(path), 51)
        wb.Close(False)
    finally:
        x.Quit()
        del x


@needs_excel
def test_excel_web_formula_is_not_run(tmp_path, web):
    url, hits = web
    src = tmp_path / "w.xlsx"
    make_workbook(src, [("Sheet1", [f'=WEBSERVICE("{url}/xlsx")', "=1+1"])])
    hits.clear()                                   # making the test file ran it once
    engine.convert(str(src), "pdf")
    engine.convert(str(src), "csv")
    assert hits == []


def test_cleaner_removes_links_but_keeps_hyperlinks():
    rels = (b'<Relationship Id="a" Type="x/image" Target="http://evil/p.png" TargetMode="External"/>'
            b'<Relationship Id="b" Type="x/hyperlink" Target="http://ok/" TargetMode="External"/>'
            b'<Relationship Id="c" Type="x/image" Target="media/p.png"/>')
    out = offline.clean_part("word/_rels/document.xml.rels", rels)
    assert b"evil" not in out and b"http://ok/" in out and b"media/p.png" in out
    xml = b'<w:instrText> INCLUDEPICTURE "http://evil/x" </w:instrText>'
    assert b"INCLUDEPICTURE" not in offline.clean_part("word/document.xml", xml)
    sheet = b'<c><f>_xlfn.WEBSERVICE("http://evil")</f><v>1</v></c><c><f>SUM(A1:A2)</f></c>'
    out = offline.clean_part("xl/worksheets/sheet1.xml", sheet)
    assert b"evil" not in out and b"<f>NA()</f><v>1</v>" in out and b"<f>SUM(A1:A2)</f>" in out
    odf = b'<draw:image xlink:href="http://evil/p.png"/><text:a xlink:href="http://ok/">x</text:a>'
    out = offline.clean_part("content.xml", odf)
    assert b"evil" not in out and b"http://ok/" in out


# ---------------- 5. shared PDFs carry no author or title ----------------
@pytest.mark.parametrize("target", ["a:wa", "a:discord", "a:email", "a:size", "a:rotr", "a:strip", "a:pages"])
def test_pdf_share_removes_author_and_title(tmp_path, target):
    src = tmp_path / "m.pdf"
    Image.new("RGB", (200, 300), "white").save(src, "PDF", author="SecretAuthor", title="SecretTitle")
    out = engine.convert(str(src), target, opts={"bytes": 200_000, "pages": "1"})[0]
    doc = pdfium.PdfDocument(out)
    assert (doc.get_metadata_value("Author"), doc.get_metadata_value("Title")) == ("", "")
    doc.close()
    assert b"SecretAuthor" not in open(out, "rb").read()


def test_pdf_rotate_still_rotates(tmp_path):
    src = tmp_path / "r.pdf"
    blank_pdf(src, 2)
    doc = pdfium.PdfDocument(engine.convert(str(src), "a:rotr")[0])
    assert [doc[i].get_rotation() for i in range(len(doc))] == [90, 90]
    doc.close()


# ---------------- 6-8. spreadsheets ----------------
def test_csv_reader_keeps_what_was_typed(tmp_path):
    (tmp_path / "a.csv").write_text("id;name;n\n007;José;1234567890123456789\n42;=1+1;1.5\n", encoding="utf-8")
    rows, cut = sheets.read(str(tmp_path / "a.csv"))
    assert not cut
    assert rows[1] == ["'007", "'José", "'1234567890123456789"]
    assert rows[2] == [42.0, "'=1+1", 1.5]


@needs_excel
def test_csv_to_excel_and_back_changes_nothing(tmp_path):
    text = "id,name,card,date,city,price\n007,José,1234567890123456789,1-2,漢字 Привет ₹,1.50\n"
    (tmp_path / "a.csv").write_text(text, encoding="utf-8")
    book = engine.convert(str(tmp_path / "a.csv"), "xlsx")[0]
    back = engine.convert(book, "csv")[0]
    assert open(back, encoding="utf-8-sig").read().splitlines() == text.splitlines()


@needs_excel
def test_every_sheet_becomes_a_csv(tmp_path):
    make_workbook(tmp_path / "two.xlsx", [("First", ["SHEET-ONE"]), ("Second", ["SHEET-TWO"])])
    tok = engine.CancelToken()
    outs = engine.convert(str(tmp_path / "two.xlsx"), "csv", token=tok)
    assert [os.path.basename(o) for o in outs] == ["two.csv", "two - Second.csv"]
    assert "SHEET-ONE" in open(outs[0], encoding="utf-8-sig").read()
    assert "SHEET-TWO" in open(outs[1], encoding="utf-8-sig").read()
    assert "2 sheets" in tok.notes[0]


# ---------------- 9-11. pictures ----------------
@pytest.fixture
def sideways(tmp_path):
    im = Image.new("RGB", (400, 300), "white")
    ImageDraw.Draw(im).rectangle((0, 0, 100, 300), fill="red")
    ex = Image.Exif()
    ex[274] = 6                                    # "turn me a quarter clockwise to view"
    im.save(tmp_path / "phone.jpg", exif=ex)
    return tmp_path / "phone.jpg"


@pytest.mark.parametrize("target", ["png", "webp", "gif", "bmp"])
def test_phone_photo_converts_the_right_way_up(sideways, target):
    with Image.open(engine.convert(str(sideways), target)[0]) as out:
        assert out.size == (300, 400)
        r, g, _ = out.convert("RGB").getpixel((150, 20))
        assert r > 200 and g < 60                  # the red edge is now on top


def animation(path, fmt):
    frames = [Image.new("RGB", (100, 80), c) for c in ("red", "green", "blue", "yellow")]
    frames[0].save(path, fmt, save_all=True, append_images=frames[1:], duration=120)
    return str(path)


def frame_count(path):
    with Image.open(path) as im:
        return getattr(im, "n_frames", 1)


@pytest.mark.parametrize("ext,fmt", [("webp", "WEBP"), ("png", "PNG"), ("tiff", "TIFF")])
@pytest.mark.parametrize("target", ["a:rotr", "a:r50", "a:strip"])
def test_edits_keep_every_frame(tmp_path, ext, fmt, target):
    src = animation(tmp_path / f"anim.{ext}", fmt)
    assert frame_count(engine.convert(src, target)[0]) == 4


@pytest.mark.parametrize("ext,fmt,target", [("webp", "WEBP", "gif"), ("png", "PNG", "gif"), ("png", "PNG", "webp"),
                                            ("gif", "GIF", "webp")])
def test_conversions_keep_the_animation(tmp_path, ext, fmt, target):
    assert frame_count(engine.convert(animation(tmp_path / f"anim.{ext}", fmt), target)[0]) == 4


def test_multi_page_tiff_becomes_a_multi_page_pdf(tmp_path):
    doc = pdfium.PdfDocument(engine.convert(animation(tmp_path / "scan.tiff", "TIFF"), "pdf")[0])
    assert len(doc) == 4
    doc.close()


def test_still_formats_say_that_frames_were_dropped(tmp_path):
    tok = engine.CancelToken()
    engine.convert(animation(tmp_path / "anim.webp", "WEBP"), "png", token=tok)
    assert "first of 4" in tok.notes[0] and tok.lost_something()


@pytest.mark.parametrize("target", ["jpg", "webp", "a:wa", "a:web"])
def test_16_bit_picture_is_not_turned_white(tmp_path, target):
    Image.new("I;16", (50, 50), 40000).save(tmp_path / "deep.png")
    with Image.open(engine.convert(str(tmp_path / "deep.png"), target)[0]) as out:
        assert abs(out.convert("L").getpixel((25, 25)) - 156) <= 3


def test_transparency_survives_webp(tmp_path):
    p = Image.new("P", (20, 20), 0)
    p.putpalette([255, 0, 0] * 256)
    p.save(tmp_path / "t.png", transparency=0)
    with Image.open(engine.convert(str(tmp_path / "t.png"), "webp")[0]) as out:
        assert out.convert("RGBA").getpixel((5, 5))[3] == 0


# ---------------- 12. pictures inside Markdown / HTML ----------------
@needs_pandoc
@pytest.mark.parametrize("name", ["report.md", "report.html"])
@pytest.mark.parametrize("target", ["docx", "epub", "odt"])
def test_local_pictures_are_included(tmp_path, name, target):
    Image.new("RGB", (40, 40), "red").save(tmp_path / "my chart.png")
    body = "# R\n\n![chart](my%20chart.png)\n" if name.endswith("md") else "<h1>R</h1><img src='my%20chart.png'>"
    (tmp_path / name).write_text(body)
    tok = engine.CancelToken()
    assert zip_bytes(engine.convert(str(tmp_path / name), target, token=tok)[0], ".png")
    assert not tok.notes


@needs_pandoc
def test_pictures_outside_the_folder_are_left_out(tmp_path):
    Image.new("RGB", (40, 40), "red").save(tmp_path / "private.png")
    inner = tmp_path / "download"
    inner.mkdir()
    (inner / "a.md").write_text("![x](../private.png)\n\n![y](%s)\n" % str(tmp_path / "private.png").replace("\\", "/"))
    tok = engine.CancelToken()
    assert not zip_bytes(engine.convert(str(inner / "a.md"), "docx", token=tok)[0], ".png")
    assert "2 pictures" in tok.notes[0]


# ---------------- 13-14. truncation and the Recycle Bin ----------------
@pytest.mark.parametrize("target", ["jpg", "a:split"])
def test_long_pdf_says_it_stopped(tmp_path, monkeypatch, target):
    monkeypatch.setattr(engine, "PDF_MAX_PAGES", 6)
    blank_pdf(tmp_path / "book.pdf", 9)
    tok = engine.CancelToken()
    engine.convert(str(tmp_path / "book.pdf"), target, token=tok)
    assert "first 6 of 9" in tok.notes[0]


def run_job(src, target, opts):
    done = threading.Event()
    seen = []
    jm = jobs.JobManager(lambda b: None, lambda b: (seen.append(b), done.set()),
                         lambda: {"light": 1, "media": 1, "office": 1})
    jm.submit([(str(src), target, opts)])
    assert done.wait(120)
    jm.shutdown()
    return seen[0]


def test_original_is_only_recycled_when_nothing_is_lost(tmp_path, monkeypatch):
    gone = []
    monkeypatch.setattr(engine, "recycle", lambda p: gone.append(os.path.basename(p)) or True)
    animation(tmp_path / "anim.gif", "GIF")
    Image.new("RGB", (20, 20)).save(tmp_path / "still.png")
    Image.new("RGB", (100, 100), "white").save(tmp_path / "doc.pdf")
    Image.new("RGB", (100, 100), "white").save(tmp_path / "page.pdf")
    kept = run_job(tmp_path / "anim.gif", "png", {"recycle": True})
    run_job(tmp_path / "doc.pdf", "png", {"recycle": True})
    assert gone == [] and "Original kept" in " ".join(kept.token.notes)
    run_job(tmp_path / "still.png", "jpg", {"recycle": True})
    assert gone == ["still.png"]


@pytest.mark.parametrize("ext_in,target,lossy", [
    ("mp4", "mp3", True), ("mp4", "gif", True), ("pdf", "txt", True), ("docx", "pdf", True), ("xlsx", "csv", True),
    ("mp4", "mkv", False), ("png", "jpg", False), ("png", "pdf", False), ("wav", "flac", False)])
def test_loses_content(ext_in, target, lossy):
    assert engine.loses_content(ext_in, target) is lossy


# ---------------- 15. MP4 subtitles ----------------
@needs_ffmpeg
def test_mp4_with_subtitles_to_mkv(tmp_path):
    (tmp_path / "s.srt").write_text("1\n00:00:00,000 --> 00:00:01,000\nhello\n")
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64:d=2", "-i", tmp_path / "s.srt", "-c:v", "libx264",
           "-c:s", "mov_text", tmp_path / "v.mp4")
    out = engine.convert(str(tmp_path / "v.mp4"), "mkv")[0]
    assert engine.probe(out)[1].get("subtitle") == "subrip"


# ---------------- tiny videos the graphics card won't encode ----------------
@needs_ffmpeg
@pytest.mark.parametrize("target", ["mp4", "a:compress", "a:720", "a:discord", "a:rotr"])
def test_tiny_video_still_converts(tmp_path, target):
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=64x64:d=1", "-c:v", "libx264", tmp_path / "tiny.mkv")
    assert os.path.getsize(engine.convert(str(tmp_path / "tiny.mkv"), target)[0]) > 0


def test_software_encoder_arguments():
    args = ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0", "-pix_fmt", "yuv420p"]
    assert engine._software(args) == ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p"]


# ---------------- 16-17. pandoc processes ----------------
def test_cancel_kills_the_whole_process_tree():
    child = "import subprocess,sys,time;p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)']);time.sleep(60)"
    parent = subprocess.Popen([sys.executable, "-c", child], creationflags=0x08000000)
    try:
        for _ in range(100):
            kids = engine._descendants(parent.pid)
            if kids:
                break
            time.sleep(0.05)
        assert kids
        tok = engine.CancelToken()
        tok.add_proc(parent)
        tok.cancel()
        assert parent.wait(5) is not None
        assert all(engine._wait_pid(k, 5000) for k in kids)
    finally:
        if parent.poll() is None:
            parent.kill()


@needs_pandoc
def test_pandoc_runs_from_a_writable_temp_folder(tmp_path, monkeypatch):
    seen = []
    real = engine._run

    def spy(cmd, token, *a, **kw):
        seen.append(kw.get("cwd"))
        return real(cmd, token, *a, **kw)
    monkeypatch.setattr(engine, "_run", spy)
    (tmp_path / "a.md").write_text("# hi\n")
    engine.convert(str(tmp_path / "a.md"), "docx")
    assert seen and all(c and "hc-" in c for c in seen)
    assert not any(os.path.exists(c) for c in seen)          # and it is removed afterwards


# ---------------- 18-19. messages ----------------
def test_error_lines_skip_unrelated_warnings():
    err = "xelatex: major issue: So far, you have not checked for MiKTeX updates.\nError producing PDF.\n"
    assert engine.error_line(err) == "Error producing PDF."
    assert engine.error_line("[matroska @ 000001bb] Subtitle codec not supported") == "Subtitle codec not supported"


def test_broken_picture_message_has_no_code_or_path(tmp_path):
    (tmp_path / "broken.png").write_bytes(b"zzz")
    msg = run_job(tmp_path / "broken.png", "jpg", {}).errors[0]
    assert msg == "This picture is damaged or not really a picture"


def test_office_error_shows_the_sentence_not_the_code():
    class com_error(Exception):
        pass
    e = com_error(-2147352567, "Exception occurred.", (0, "Microsoft Word", "The file appears to be corrupted.", "x", 1, 2), None)
    assert jobs.friendly_error(e) == "The file appears to be corrupted."


def test_scanned_pdf_to_text_says_so(tmp_path):
    Image.new("RGB", (100, 100), "white").save(tmp_path / "scan.pdf")
    with pytest.raises(engine.BadInput, match="scan"):
        engine.convert(str(tmp_path / "scan.pdf"), "txt")
    assert names(tmp_path) == ["scan.pdf"]


# ---------------- 20-21. small things ----------------
def test_no_text_still_calls_the_icon_purple():
    for n in ("tray.py", "welcome.py"):
        with open(os.path.join(os.path.dirname(engine.__file__), n), encoding="utf-8") as f:
            assert "purple icon" not in f.read()


def test_info_tab_has_room_for_every_row(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    ex = Image.Exif()
    ex[271], ex[272] = "Cam", "Model"
    Image.new("RGB", (40, 40)).save(tmp_path / "c.jpg", exif=ex)
    assert len(ui.Popup().info_rows) >= len(extras.inspect(str(tmp_path / "c.jpg"))) == 6
    assert app
