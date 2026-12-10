"""CSV reading for the Excel routes.

Excel's own CSV import guesses the encoding wrong (UTF-8 turns into "JosÃ©"), drops leading zeros, rounds long
numbers, turns "1-2" into a date and runs formulas, including ones that call a web address. So we read the file
ourselves and hand Excel finished cell values.
"""
import csv, io, re

import engine as E

MAX_CELLS = 2_000_000
CELL_LIMIT = 32767
_NUMBER = re.compile(r"-?(?:0|[1-9]\d*)(?:\.\d+)?")


def decode(data):
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("mbcs", "replace")      # the Windows "ANSI" code page, what old programs write


def delimiter(text):
    """Comma, semicolon, tab or pipe: whichever the first line uses most outside quotes."""
    first = next((l for l in text.splitlines() if l.strip()), "")
    bare = re.sub(r'"[^"]*"', "", first)
    best = max(",;\t|", key=bare.count)
    return best if bare.count(best) else ","


def cell(value):
    """What to put in the Excel cell: a number only when nothing would be lost, otherwise literal text
    (the leading apostrophe makes Excel store it as typed, so "=..." is never run)."""
    if value == "":
        return None
    if _NUMBER.fullmatch(value) and len(value.replace("-", "").replace(".", "")) <= 15:
        if "." not in value:
            return float(value)
        if not value.endswith("0"):          # "1.50" stays text so the zero survives
            return float(value)
    return "'" + value[:CELL_LIMIT]


def read(path):
    """-> (rows of cell values, all the same width; True if something had to be cut)."""
    with open(path, "rb") as f:
        text = decode(f.read()).replace("\x00", "")
    csv.field_size_limit(10 ** 8)
    rows, width, total, cut = [], 0, 0, False
    for raw in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter(text)):
        total += max(1, len(raw))
        if total > MAX_CELLS or len(rows) >= 1_048_576 or len(raw) > 16384:
            raise E.BadInput("This CSV is too large for Excel")
        cut = cut or any(len(v) > CELL_LIMIT for v in raw)
        rows.append([cell(v) for v in raw])
        width = max(width, len(raw))
    return [r + [None] * (width - len(r)) for r in rows] if width else [], cut
