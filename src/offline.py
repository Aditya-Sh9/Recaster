"""Make a document safe to hand to Office: nothing inside it may make Word, Excel or PowerPoint go online.

Office fetches linked pictures, remote templates and web formulas on its own while it opens a file. prepare()
returns the file unchanged when it has none of those, or a cleaned temporary copy when it does. Ordinary clickable
hyperlinks are left alone (nothing happens until a person clicks one).

Limit: the old binary formats (.doc, .xls, .ppt saved in the pre-2007 layout) can't be rewritten here; Excel is
told not to recalculate them.
"""
import html, os, re, zipfile

import engine as E

MAX_UNPACKED = 600 * 1000 * 1000
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_BLOCKED = "blocked-by-recaster"

# --- Office Open XML (docx, pptx, xlsx) ---
_REL = re.compile(rb"""<(?:\w+:)?Relationship\b(?:[^>"']|"[^"]*"|'[^']*')*>""")   # ">" is legal inside quotes
_REL_TARGET = re.compile(rb"""Target\s*=\s*(?:"[^"]*"|'[^']*')""")
_REL_EXTERNAL = re.compile(rb"""\s*TargetMode\s*=\s*["']External["']""")
_REL_HYPERLINK = re.compile(rb"""Type\s*=\s*["'][^"']*/hyperlink["']""")
_REL_IMAGE = re.compile(rb"""Type\s*=\s*["'][^"']*/image["']""")
_REL_TEMPLATE = re.compile(rb"""Type\s*=\s*["'][^"']*/attachedTemplate["']""")
_REL_ID = re.compile(rb"""\bId\s*=\s*["']([^"']*)["']""")
_ATTACHED = re.compile(rb"<w:attachedTemplate\b[^>]*/>")
_PICTURE_TAG = re.compile(rb"<(?:a:blip|v:imagedata|asvg:svgBlip)\b[^>]*>")
# A linked picture becomes this 1x1 white one, stored inside the temporary copy. Leaving any link in place makes
# Word stop and ask the user about it.
_BLANK_NAME = "recaster-blank.png"
_BLANK_PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010802000000907753de0000000c4944415408d763f8ffff3f"
                           "0005fe02fe0def46b80000000049454e44ae426082")
_INSTR_TEXT = re.compile(rb"(<w:(?:del)?[iI]nstrText\b[^>]*>)([^<]*)(</w:(?:del)?[iI]nstrText>)")
_FLD_CHAR = re.compile(rb"<w:fldChar\b[^>]*>")
_INSTR_ATTR = re.compile(rb"""(\bw:instr\s*=\s*")([^"]*)(")""")
_FIELD = re.compile(rb"\b(INCLUDEPICTURE|INCLUDETEXT|IMPORT|DDEAUTO|DDE|LINK)\b", re.I)
_WEB_FUNC = re.compile(rb"(?<![A-Za-z0-9_.])(?:_xlfn\.)?(?:_xlws\.)?(?:WEBSERVICE|IMAGE|IMPORTDATA|IMPORTTEXT|IMPORTCSV|RTD)\s*\(", re.I)
_FORMULA = re.compile(rb"(<(?:\w+:)?(f|definedName|formula|formula1|formula2)\b[^>]*(?<!/)>)([^<]*)(</(?:\w+:)?\2>)")
_REFRESH = re.compile(rb"""\b(refreshOnLoad)\s*=\s*"(?:1|true)\"""")

# --- OpenDocument (odt) ---
_ODF_TAG = re.compile(rb"<(?:draw|text:section-source|table:table-source|script)[^>]*>")
_ODF_HREF = re.compile(rb"""xlink:href\s*=\s*(["'])(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//|\\\\|\.\./\.\./)(?:(?!\1).)*\1""", re.S)

# --- RTF ---
_RTF_FIELD = re.compile(rb"\b(INCLUDEPICTURE|INCLUDETEXT|IMPORT|DDEAUTO|DDE|LINK)\b", re.I)
_RTF_TEMPLATE = re.compile(rb"\{\\\*\\template [^{}]*\}")


def _clean_rel(m):
    tag = m.group(0)
    if not _REL_EXTERNAL.search(tag) or _REL_HYPERLINK.search(tag):
        return tag
    if _REL_IMAGE.search(tag):
        return _REL_TARGET.sub(b'Target="/' + _BLANK_NAME.encode() + b'"', _REL_EXTERNAL.sub(b"", tag))
    if _REL_TEMPLATE.search(tag):
        return b""                       # its one reference (in settings.xml) is removed too
    return _REL_TARGET.sub(b'Target="' + _BLOCKED.encode() + b'"', tag)


def _blanked_ids(rels):
    """Ids of the linked pictures that one .rels file points at."""
    out = set()
    for tag in _REL.findall(rels):
        if _REL_EXTERNAL.search(tag) and _REL_IMAGE.search(tag):
            m = _REL_ID.search(tag)
            if m:
                out.add(m.group(1))
    return out


def _unlink_pictures(data, ids):
    """In the XML that shows those pictures, turn "linked" references into "stored inside" ones."""
    def fix(m):
        tag = m.group(0)
        for rid in ids:
            q = b'"' + rid + b'"'
            link, embed = b" r:link=" + q, b" r:embed=" + q
            if link in tag:
                tag = tag.replace(link, b"" if b" r:embed=" in tag else embed)
            tag = tag.replace(b" r:href=" + q, b"" if b" r:id=" in tag else b" r:id=" + q)
        return tag
    return _PICTURE_TAG.sub(fix, data)


def _owner(rels_name):
    """"word/_rels/document.xml.rels" -> "word/document.xml"."""
    folder, _, base = rels_name.rpartition("_rels/")
    return folder + base[:-5]


def _disarm(text):
    """Field instruction (XML-escaped bytes) -> the same bytes, or a harmless version if it would load something."""
    plain = html.unescape(text.decode("utf-8", "replace")).encode("utf-8")      # sees through &#73;NCLUDE...
    if not _FIELD.search(plain):
        return text
    return html.escape(_FIELD.sub(b"QUOTE", plain).decode("utf-8", "replace"), quote=True).encode("utf-8")


def _clean_field(m):
    return m.group(1) + _disarm(m.group(2)) + m.group(3)


def _clean_split_fields(data):
    """Word may spread one instruction over several runs ("INCLUDE" + "PICTURE ..."), so judge them joined up.
    Everything between two fldChar marks belongs to the same instruction."""
    out, pos = [], 0
    for stop in [m.start() for m in _FLD_CHAR.finditer(data)] + [len(data)]:
        part, pos = data[pos:stop], stop
        texts = [m.group(2) for m in _INSTR_TEXT.finditer(part)]
        joined = b"".join(texts)
        if len(texts) > 1 and _disarm(joined) != joined:
            pieces = iter([_disarm(joined)] + [b""] * (len(texts) - 1))
            part = _INSTR_TEXT.sub(lambda m: m.group(1) + next(pieces) + m.group(3), part)
        out.append(part)
    return b"".join(out)


def _as_utf8(data):
    """XML parts may legally be UTF-16; the patterns here only read UTF-8."""
    if not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data
    text = data.decode("utf-16", "replace")
    return re.sub(r"""(<\?xml[^>]*?)\s+encoding\s*=\s*["'][^"']*["']""", r"\1", text, count=1).encode("utf-8")


def _clean_formula(m):
    body = m.group(3)
    return m.group(1) + (b"NA()" if _WEB_FUNC.search(body) else body) + m.group(4)


def clean_part(name, data):
    """One file from inside a zipped document -> the same bytes, or a version that can't go online."""
    low = name.lower()
    if low.endswith((".rels", ".xml")):
        data = _as_utf8(data)
    if low.endswith(".rels"):
        return _REL.sub(_clean_rel, data)
    if low.startswith("word/") and low.endswith(".xml"):
        if low == "word/settings.xml":
            data = _ATTACHED.sub(b"", data)
        return _INSTR_ATTR.sub(_clean_field, _INSTR_TEXT.sub(_clean_field, _clean_split_fields(data)))
    if low == "xl/connections.xml":
        return _REFRESH.sub(rb'\1="0"', data)
    if low.startswith("xl/") and low.endswith(".xml"):
        return _FORMULA.sub(_clean_formula, data)
    if low in ("content.xml", "styles.xml"):
        return _ODF_TAG.sub(lambda m: _ODF_HREF.sub(b'xlink:href="' + _BLOCKED.encode() + b'"', m.group(0)), data)
    return data


def _clean_zip(src, dst):
    """Write a cleaned copy of a zipped document to dst. Returns True if anything had to change."""
    changed = False
    try:
        with zipfile.ZipFile(src) as zin:
            infos = zin.infolist()
            if sum(i.file_size for i in infos) > MAX_UNPACKED:
                raise E.BadInput("Document is too large")
            blanked = {}
            for info in infos:
                if info.filename.lower().endswith(".rels"):
                    ids = _blanked_ids(_as_utf8(zin.read(info)))
                    if ids:
                        blanked[_owner(info.filename)] = ids
            with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
                for info in infos:
                    data = zin.read(info)
                    new = clean_part(info.filename, data)
                    if info.filename in blanked:
                        new = _unlink_pictures(new, blanked[info.filename])
                    if info.filename == "[Content_Types].xml" and blanked and b'Extension="png"' not in new:
                        new = new.replace(b"</Types>", b'<Default Extension="png" ContentType="image/png"/></Types>')
                    changed = changed or new != data
                    zout.writestr(info, new, compress_type=info.compress_type)
                if blanked:
                    zout.writestr(_BLANK_NAME, _BLANK_PNG)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError):
        raise E.BadInput("This file is damaged or password protected")
    return changed


def prepare(src, tmpdir, token=None):
    """-> the path Office should open. Refuses files whose content isn't a real document (Office would otherwise
    open a web page renamed to .doc and load everything it points to)."""
    with open(src, "rb") as f:
        head = f.read(8)
    out = os.path.join(tmpdir, os.path.basename(src))
    if head.startswith(_OLE):
        return src
    if head.startswith(b"PK"):
        changed = _clean_zip(src, out)
    elif head.startswith(b"{\\rt"):
        with open(src, "rb") as f:
            data = f.read()
        new = _RTF_TEMPLATE.sub(b"", _RTF_FIELD.sub(b"QUOTE", data))
        changed = new != data
        if changed:
            with open(out, "wb") as f:
                f.write(new)
    elif not head:
        return src          # an empty file has nothing in it to fetch
    else:
        raise E.BadInput("This isn't a real Office document")
    if changed and token is not None:
        token.note("Web links inside the file were not loaded")
    return out if changed else src
