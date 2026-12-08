"""PDF routes through pypdfium2 on a tiny hand-written PDF (no external tools needed)."""
import os

import pytest

import engine

pytest.importorskip("pypdfium2")


def make_pdf(path, pages=2):
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{3 + i * 2} 0 R" for i in range(pages)), pages)]
    font_id = 3 + pages * 2
    for i in range(pages):
        objs.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents {4 + i * 2} 0 R "
                    f"/Resources << /Font << /F1 {font_id} 0 R >> >> >>")
        stream = f"BT /F1 18 Tf 20 150 Td (Hello page {i + 1}) Tj ET".encode()
        objs.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objs.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for n, o in enumerate(objs, 1):
        offs.append(len(out))
        out += f"{n} 0 obj\n".encode() + (o if isinstance(o, bytes) else o.encode()) + b"\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
    path.write_bytes(bytes(out))


def test_pdf_to_png_multi_page_names(tmp_path):
    src = tmp_path / "doc.pdf"
    make_pdf(src)
    outs = engine.convert(str(src), "png")
    assert [os.path.basename(o) for o in outs] == ["doc.png", "doc_p2.png"]
    from PIL import Image
    with Image.open(outs[0]) as im:
        assert im.size == (625, 417)  # 300x200 pt at 150 dpi


def test_pdf_to_jpg_and_txt(tmp_path):
    src = tmp_path / "doc.pdf"
    make_pdf(src, pages=1)
    assert [os.path.basename(o) for o in engine.convert(str(src), "jpg")] == ["doc.jpg"]
    txt = engine.convert(str(src), "txt")[0]
    assert "Hello page 1" in open(txt, encoding="utf-8").read()


def test_broken_pdf_leaves_nothing(tmp_path):
    src = tmp_path / "bad.pdf"
    src.write_bytes(b"%PDF-1.4 nope")
    with pytest.raises(RuntimeError):
        engine.convert(str(src), "png")
    assert sorted(os.listdir(tmp_path)) == ["bad.pdf"]


def test_long_pdf_goes_into_a_folder_named_after_it(tmp_path):
    src = tmp_path / "report.pdf"
    make_pdf(src, pages=6)
    outs = engine.convert(str(src), "jpg")
    assert outs[0] == str(tmp_path / "report") and os.path.isdir(outs[0])
    pages = sorted(os.listdir(outs[0]))
    assert pages == [f"report_p0{i}.jpg" for i in range(1, 7)]
    assert not (tmp_path / "report.jpg").exists()          # no loose placeholder left next to the PDF
    assert engine.output_size(outs) > 0 and engine.first_file(outs).endswith("report_p01.jpg")


def test_folder_name_taken_gets_a_number(tmp_path):
    src = tmp_path / "report.pdf"
    make_pdf(src, pages=5)
    (tmp_path / "report").mkdir()
    (tmp_path / "report" / "mine.txt").write_text("keep")
    outs = engine.convert(str(src), "png")
    assert os.path.basename(outs[0]) == "report (1)"
    assert (tmp_path / "report" / "mine.txt").read_text() == "keep" and os.listdir(tmp_path / "report") == ["mine.txt"]
    outs2 = engine.convert(str(src), "png")
    assert os.path.basename(outs2[0]) == "report (2)"


def test_four_pages_stay_loose_files(tmp_path):
    src = tmp_path / "short.pdf"
    make_pdf(src, pages=4)
    outs = engine.convert(str(src), "png")
    assert [os.path.basename(o) for o in outs] == ["short.png", "short_p2.png", "short_p3.png", "short_p4.png"]


def test_cancelled_long_pdf_leaves_no_folder(tmp_path):
    src = tmp_path / "report.pdf"
    make_pdf(src, pages=8)
    tok = engine.CancelToken()
    seen = []

    def prog(f):
        seen.append(f)
        if len(seen) == 3:
            tok.cancel()
    with pytest.raises(engine.Cancelled):
        engine.convert(str(src), "jpg", prog, tok)
    assert sorted(os.listdir(tmp_path)) == ["report.pdf"]
