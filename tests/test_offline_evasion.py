"""Disguised web links in documents. Each one is a legal way to write a link, so the cleaner has to see through it."""
import html
import re

import pytest

import offline

TYPES = b"http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
WEB = b"http://tracker.example"


def document(xml):
    return offline.clean_part("word/document.xml", xml)


def field(*parts):
    """A Word field whose instruction is split over several runs, as Word itself often saves it."""
    runs = b"".join(b"<w:r><w:instrText>" + p + b"</w:instrText></w:r>" for p in parts)
    return (b'<w:p><w:r><w:fldChar w:fldCharType="begin"/></w:r>' + runs
            + b'<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>shown</w:t></w:r></w:p>')


@pytest.mark.parametrize("xml", [
    field(b'INCLUDEPICTURE "' + WEB + b'"'),
    field(b"INCLUDE", b'PICTURE "' + WEB + b'"'),
    field(b"INCL", b"UDEPIC", b'TURE "' + WEB + b'"'),
    field(b'&#73;NCLUDEPICTURE "' + WEB + b'"'),
    field(b'&#x49;NCLUDEPICTURE "' + WEB + b'"'),
], ids=["plain", "two runs", "three runs", "decimal entity", "hex entity"])
def test_picture_fields_are_disarmed(xml):
    out = document(xml)
    joined = b"".join(re.findall(rb"<w:instrText>([^<]*)</w:instrText>", out))
    assert "INCLUDEPICTURE" not in html.unescape(joined.decode())
    assert b"<w:t>shown</w:t>" in out, "the text on the page must stay"


def test_harmless_fields_are_left_exactly_as_they_were():
    for xml in (field(b" PAGE "), field(b"TOC \\o ", b'"1-3"'), field(b'HYPERLINK "' + WEB + b'"')):
        assert document(xml) == xml


def rel(target, quote=b'"'):
    q = quote
    return (b"<Relationship Id=" + q + b"r1" + q + b" Type=" + q + TYPES + b"oleObject" + q
            + b" Target=" + q + target + q + b" TargetMode=" + q + b"External" + q + b"/>")


@pytest.mark.parametrize("data", [rel(WEB), rel(WEB + b"/?a>b"), rel(WEB, b"'")], ids=["plain", "with >", "single quotes"])
def test_external_objects_are_blocked(data):
    assert WEB not in offline.clean_part("word/_rels/document.xml.rels", data)


def test_utf16_parts_are_cleaned_too():
    xml = '<?xml version="1.0" encoding="UTF-16"?>' + rel(WEB).decode()
    out = offline.clean_part("word/_rels/document.xml.rels", xml.encode("utf-16"))
    assert WEB not in out and WEB.decode().encode("utf-16-le") not in out


@pytest.mark.parametrize("quote", [b'"', b"'"])
def test_opendocument_links_are_blocked(quote):
    data = b"<draw:image xlink:href=" + quote + WEB + b"/a.png" + quote + b"/>"
    assert WEB not in offline.clean_part("content.xml", data)


def test_opendocument_inner_pictures_stay():
    data = b'<draw:image xlink:href="Pictures/a.png"/>'
    assert offline.clean_part("content.xml", data) == data


def test_rtf_link_field_is_disarmed(tmp_path):
    src = tmp_path / "a.rtf"
    src.write_bytes(b'{\\rtf1{\\field{\\*\\fldinst LINK Excel.Sheet "' + WEB + b'"}}}')
    (tmp_path / "out").mkdir()
    with open(offline.prepare(str(src), str(tmp_path / "out")), "rb") as f:
        assert b"LINK" not in f.read()


def test_rtf_hyperlink_is_kept(tmp_path):
    src = tmp_path / "a.rtf"
    src.write_bytes(b'{\\rtf1{\\field{\\*\\fldinst HYPERLINK "' + WEB + b'"}}}')
    assert offline.prepare(str(src), str(tmp_path)) == str(src)
