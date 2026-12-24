"""Share presets, edits and file inspection (added in 1.1.0). engine.convert() calls run() for these actions.

Same rules as the rest of the engine: local only, never overwrite, ffmpeg gets argument lists, and everything
created is deleted by the caller if something fails. Share outputs carry no metadata (no GPS, no camera name).
"""
import io, os, re, shutil, hashlib, tempfile, time

import engine as E
import pictures

KB, MB = 1000, 1000 * 1000

# Upload limits the Share presets aim under, in bytes (decimal MB, so they also pass limits counted in MiB).
DISCORD_LIMIT = 19 * MB          # Discord rejects some files near its limit, so stay under 19 MB
EMAIL_LIMIT = 18 * MB            # mail adds about a third when encoding; 18 MB passes the common 25 MB cap
WA_VIDEO_LIMIT = 63 * MB         # WhatsApp takes chat videos up to 64 MB
WA_FILE_LIMIT = 2000 * MB        # ...and documents up to 2 GB

SIZE_MIN, SIZE_MAX = 20 * KB, 4000 * MB

SHARE = ("a:wa", "a:discord", "a:twitter", "a:email", "a:square", "a:web")
RESIZE = ("a:r75", "a:r50", "a:r25")
ROTATE = ("a:rotr", "a:rotl", "a:rot180")

IMAGE_ACTIONS = list(SHARE) + list(RESIZE) + list(ROTATE) + ["a:strip", "a:size"]
VIDEO_SHARE = ["a:discord", "a:twitter", "a:email"]
VIDEO_EDIT = list(ROTATE) + ["a:strip", "a:size"]
AUDIO_EXTRA = ["a:wa", "a:discord", "a:email", "a:strip", "a:size"]
PDF_ACTIONS = ["a:wa", "a:discord", "a:email", "a:small", "a:pages", "a:split"] + list(ROTATE) + ["a:strip", "a:size"]
EDITABLE_IMAGES = {"jpg", "jpeg", "png", "webp", "bmp", "tiff", "tif"}

LABELS = {"a:discord": "Discord", "a:twitter": "Twitter", "a:email": "Email", "a:square": "Square post",
          "a:web": "Web (WebP)", "a:r75": "Resize 75%", "a:r50": "Resize 50%", "a:r25": "Resize 25%",
          "a:rotr": "Rotate right", "a:rotl": "Rotate left", "a:rot180": "Turn upside down",
          "a:strip": "Remove metadata", "a:size": "Under a size…", "a:small": "Compress PDF",
          "a:pages": "Pick pages…", "a:split": "Split pages"}

_SUFFIX = {"a:discord": " (Discord)", "a:twitter": " (Twitter)", "a:email": " (email)", "a:square": " (square)",
           "a:web": " (web)", "a:r75": " (75%)", "a:r50": " (50%)", "a:r25": " (25%)", "a:rotr": " (rotated)",
           "a:rotl": " (rotated)", "a:rot180": " (rotated)", "a:strip": " (no metadata)", "a:size": " (smaller)",
           "a:small": " (compressed)", "a:pages": " (pages)", "a:split": " (split)", "a:wa": " (WhatsApp)"}


# ---------------- small parsers (pure, tested) ----------------
_SIZE_RE = re.compile(r"^\s*(\d{1,7}(?:[.,]\d{1,3})?)\s*(kb|k|mb|m|gb|g)?\s*$", re.I)


def parse_size(text):
    """"200 KB", "1.5mb", "2" (= MB) -> bytes. Raises BadInput."""
    m = _SIZE_RE.match(text or "")
    if not m:
        raise E.BadInput("Type a size like 200 KB or 2 MB")
    unit = (m.group(2) or "mb")[0].lower()
    number = re.sub(r"^([1-9]\d{0,3}),(\d{3})$", r"\1\2", m.group(1)).replace(",", ".")   # 1,500 is 1500; 1,5 is 1.5
    n = int(float(number) * {"k": KB, "m": MB, "g": 1000 * MB}[unit])
    if not SIZE_MIN <= n <= SIZE_MAX:
        raise E.BadInput("Pick a size between 20 KB and 4 GB")
    return n


def parse_pages(text, count=None):
    """"1-3, 5" -> [0, 1, 2, 4] (zero based, in the order typed, no repeats). Raises BadInput."""
    out, seen = [], set()
    parts = [p.strip() for p in (text or "").split(",") if p.strip()]
    if not parts or len(text) > 200:
        raise E.BadInput("Type pages like 1-3, 5")
    for p in parts:
        m = re.match(r"^(\d{1,4})(?:\s*-\s*(\d{1,4}))?$", p)
        if not m:
            raise E.BadInput("Type pages like 1-3, 5")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a < 1 or b < a or b > 5000:
            raise E.BadInput("Type pages like 1-3, 5")
        if count is not None and b > count:
            raise E.BadInput(f"This PDF has {count} page{'s' if count != 1 else ''}")
        for i in range(a - 1, b):
            if i not in seen:
                seen.add(i)
                out.append(i)
    return out


def human(n):
    if n >= MB:
        return f"{n / MB:.1f} MB"
    return f"{max(1, round(n / KB))} KB"


def top_defaults(ext, targets):
    """What the "Most used" tab shows before you have any history."""
    first = list(targets[:4])
    if ext == "pdf":
        return ["a:small", "a:pages", "jpg", "a:size"] + first
    if ext in E.VIDEO:
        return ["a:wa", "a:discord", "a:trim", "mp3"] + first
    if ext in E.AUDIO:
        return first[:2] + ["a:trim", "a:wa"] + first
    if ext in EDITABLE_IMAGES or ext in ("heic", "heif"):
        return ["a:wa", "a:discord"] + first[:1] + ["a:size"] + first
    return first


def output_spec(stem, ext_in, target, opts):
    """-> (file stem, extension) for an extra action."""
    suffix = _SUFFIX.get(target, "")
    if target == "a:size":
        suffix = f" (under {human(int(opts.get('bytes', 0))).replace('.0 ', ' ')})"
    if ext_in == "pdf":
        ext = "pdf"
    elif ext_in in E.VIDEO:
        ext = ext_in if target == "a:strip" else "mp4"
    elif ext_in in E.AUDIO:
        keep = target == "a:strip" or (target != "a:size" and ext_in in ("mp3", "m4a"))
        ext = ext_in if keep else "m4a"
    elif target == "a:web":
        ext = "webp"
    elif target in SHARE or target == "a:size" or ext_in in ("heic", "heif"):
        ext = "jpg"
    else:
        ext = ext_in
    return stem + suffix, ext


# ---------------- images ----------------
def _load_image(src, ext_in):
    Image = E._pil()
    from PIL import ImageOps
    if ext_in in ("heic", "heif"):
        E._heif()
    try:
        with Image.open(src) as im:
            if im.size[0] * im.size[1] > E.MAX_PIXELS:
                raise E.BadInput("Image too large")
            icc = im.info.get("icc_profile")
            out = ImageOps.exif_transpose(im)     # keep it the right way up once the EXIF tag is gone
            out.load()
    except Image.DecompressionBombError:
        raise E.BadInput("Image too large")
    return out, icc


def _flatten(im):
    Image = E._pil()
    im = pictures.to_8bit(im)
    if im.mode in ("RGBA", "LA", "PA") or (im.mode == "P" and "transparency" in im.info):
        rgba = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    return im if im.mode in ("RGB", "L") else im.convert("RGB")


def _long_side(im, limit):
    if max(im.size) <= limit:
        return im
    Image = E._pil()
    k = limit / max(im.size)
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)


def _jpeg_bytes(im, quality, icc):
    b = io.BytesIO()
    im.save(b, "JPEG", quality=quality, optimize=True, progressive=True, **({"icc_profile": icc} if icc else {}))
    return b.getvalue()


def _fit_jpeg(im, limit, icc, token, qualities=(92, 85, 78, 70, 60, 50)):
    """Best-looking JPEG at or under `limit` bytes: lower the quality first, then the size in pixels."""
    im = _flatten(im)
    for _ in range(12):
        for q in qualities:
            token.check()
            data = _jpeg_bytes(im, q, icc)
            if len(data) <= limit:
                return data
        k = max(0.4, min(0.9, (limit / len(data)) ** 0.5))
        if min(im.size) * k < 24:
            break
        im = _long_side(im, int(max(im.size) * k))
    raise E.BadInput("Can't make it that small")


def _save_like(im, ext, dst, icc):
    """Save in the source's own format, without metadata."""
    fmt = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "webp": "WEBP", "bmp": "BMP", "tif": "TIFF",
           "tiff": "TIFF"}[ext]
    kw = {}
    if fmt == "JPEG":
        im, kw = _flatten(im), {"quality": 95}
    elif fmt == "WEBP":
        kw = {"quality": 92}
    if icc and fmt != "BMP":
        kw["icc_profile"] = icc          # colours, not personal data
    clean = im.copy()
    clean.info = {k: v for k, v in im.info.items() if k == "transparency"}
    clean.save(dst, fmt, **kw)


def strip_jpeg(data):
    """Drop every metadata block from a JPEG without re-encoding it. Keeps JFIF, the colour profile and Adobe's
    colour flag; stops at the end of the picture, so anything appended after it (motion-photo video) goes too.
    Returns None if the bytes don't parse."""
    if data[:2] != b"\xff\xd8":
        return None
    out, i, n = [data[:2]], 2, len(data)
    while i + 2 <= n:
        if data[i] != 0xFF:
            return None
        m = data[i + 1]
        if m == 0xFF:                        # padding
            i += 1
            continue
        if m == 0xD9:                        # end of picture
            out.append(data[i:i + 2])
            return b"".join(out)
        if i + 4 > n:
            return None
        end = i + 2 + int.from_bytes(data[i + 2:i + 4], "big")
        if end > n:
            return None
        seg = data[i:end]
        keep = not (0xE0 <= m <= 0xEF or m == 0xFE) or m in (0xE0, 0xEE) or (m == 0xE2 and seg[4:15] == b"ICC_PROFILE")
        if keep:
            out.append(seg)
        i = end
        if m == 0xDA:                        # picture data follows: copy up to the next real marker
            j = i
            while True:
                j = data.find(b"\xff", j)
                if j < 0 or j + 1 >= n:
                    return None
                nxt = data[j + 1]
                if nxt == 0x00 or 0xD0 <= nxt <= 0xD7:
                    j += 2
                elif nxt == 0xFF:
                    j += 1
                else:
                    break
            out.append(data[i:j])
            i = j
    return None


def _resized(im, target):
    Image = E._pil()
    k = int(target[3:]) / 100
    if im.mode == "P":
        im = im.convert("RGBA")
    return im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS)


def _turned(im, target):
    T = E._pil().Transpose
    return im.transpose({"a:rotr": T.ROTATE_270, "a:rotl": T.ROTATE_90, "a:rot180": T.ROTATE_180}[target])


def _edit_all_frames(src, target, dst, token):
    """Resize/rotate/strip/web on an animation or multi-page picture, keeping every frame.
    Returns False when the source has only one (the normal path handles it)."""
    Image = E._pil()
    ext_out = os.path.splitext(dst)[1].lower().lstrip(".")
    if ext_out not in ("png", "webp", "tif", "tiff"):
        return False
    with Image.open(src) as im:
        if pictures.frame_count(im) < 2:
            return False
        if im.size[0] * im.size[1] > E.MAX_PIXELS:
            raise E.BadInput("Image too large")
        if target in RESIZE:
            change = lambda f: _resized(f, target)
        elif target in ROTATE:
            change = lambda f: _turned(f, target)
        elif target == "a:web":
            change = lambda f: _long_side(f, 1920)
        else:
            change = lambda f: f
        pics, durations = pictures.frames(im, token, change)
        fmt = {"png": "PNG", "webp": "WEBP", "tif": "TIFF", "tiff": "TIFF"}[ext_out]
        for p in pics:
            p.info = {}                      # no metadata carried over
        kw = {"quality": 80 if target == "a:web" else 92} if fmt == "WEBP" else {}
        pictures.save_frames(pics, durations, dst, fmt, im.info.get("loop", 0), **kw)
    return True


def image_action(src, ext_in, target, dst, opts, token):
    Image = E._pil()
    if target in RESIZE + ROTATE + ("a:strip", "a:web"):
        if _edit_all_frames(src, target, dst, token):
            return
    else:
        with Image.open(src) as head:
            if pictures.frame_count(head) > 1:
                token.lose(f"Only the first {'page' if ext_in in ('tif', 'tiff') else 'frame'} was used")
    if target == "a:strip" and ext_in in ("jpg", "jpeg"):
        with Image.open(src) as probe:
            upright = probe.getexif().get(274, 1) == 1
        if upright:                          # lossless; a sideways photo needs its pixels turned, so re-save it
            with open(src, "rb") as f:
                clean = strip_jpeg(f.read())
            if clean:
                with open(dst, "wb") as f:
                    f.write(clean)
                return
    im, icc = _load_image(src, ext_in)
    token.check()
    ext_out = os.path.splitext(dst)[1].lower().lstrip(".")
    data = None
    if target == "a:wa":
        data = _fit_jpeg(_long_side(im, 1600), 5 * MB, icc, token, (85, 75, 65))
    elif target == "a:discord":
        data = _fit_jpeg(_long_side(im, 4096), DISCORD_LIMIT, icc, token)
    elif target == "a:twitter":
        data = _fit_jpeg(_long_side(im, 1600), 5 * MB, icc, token, (90, 80, 70))
    elif target == "a:email":
        data = _fit_jpeg(_long_side(im, 1600), 1 * MB, icc, token, (85, 75, 65, 55))
    elif target == "a:square":
        from PIL import ImageOps
        sq = ImageOps.fit(_flatten(im), (1080, 1080), Image.Resampling.LANCZOS)   # centre crop
        data = _jpeg_bytes(sq, 92, icc)
    elif target == "a:size":
        data = _fit_jpeg(im, int(opts["bytes"]), icc, token)
    if data is not None:
        with open(dst, "wb") as f:
            f.write(data)
        return
    if target == "a:web":
        _long_side(pictures.to_8bit(im), 1920).save(dst, "WEBP", quality=80, method=4)
        return
    if target in RESIZE:
        im = _resized(pictures.to_8bit(im), target)
    elif target in ROTATE:
        im = _turned(im, target)
    _save_like(im, ext_out, dst, icc)


# ---------------- video / audio ----------------
_NOMETA = ["-map_metadata", "-1", "-map_chapters", "-1"]


def video_plan(limit, dur, has_audio, factor=1.0):
    """-> (video kbit/s, audio kbit/s, picture height) for `dur` seconds that must land under `limit` bytes."""
    total = limit * 8 * 0.94 * factor / dur / 1000      # kbit/s
    a = 0 if not has_audio else 128 if total > 1500 else 96 if total > 600 else 64 if total > 250 else 32
    v = int(min(total - a, 12000))
    if v < 60:
        raise RuntimeError(f"Too long to fit {human(limit)} ({int(dur // 60)} min)")
    height = 1080 if v >= 3000 else 720 if v >= 1400 else 540 if v >= 800 else 480 if v >= 450 else 360
    return v, a, height


def fit_video(src, limit, dst, progress, token):
    """Re-encode so the file lands under `limit`: bitrate = budget / duration, retry smaller if it overshoots.
    A video that is already a small enough H.264 file is only re-wrapped (instant, no quality lost)."""
    dur, codecs, h, fname = E.probe(src)
    if not codecs.get("video") or dur <= 0:
        raise RuntimeError("No video track / unknown duration")
    size = os.path.getsize(src)
    if size <= limit and codecs["video"] == "h264" and codecs.get("audio") in (None, "aac", "mp3") and "mp4" in fname:
        E._ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?", "-c", "copy"] + _NOMETA + ["-movflags", "+faststart"],
                  dst, dur, progress, token)
        if os.path.getsize(dst) <= limit:
            return
    factor = 1.0
    for _ in range(4):
        v, a, height = video_plan(limit, dur, bool(codecs.get("audio")), factor)
        if E.has_nvenc():
            enc = ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-b:v", f"{v}k", "-maxrate", f"{v}k",
                   "-bufsize", f"{v * 2}k"]
        else:
            enc = ["-c:v", "libx264", "-preset", "veryfast", "-b:v", f"{v}k", "-maxrate", f"{v}k",
                   "-bufsize", f"{v * 2}k"]
        aargs = ["-c:a", "aac", "-b:a", f"{a}k", "-ac", "2"] if a else ["-an"]
        E._ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?"] + E._scale_h(height) + enc + ["-pix_fmt", "yuv420p"]
                  + aargs + _NOMETA + ["-movflags", "+faststart"], dst, dur, progress, token)
        if os.path.getsize(dst) <= limit:
            return
        factor *= 0.9 * limit / os.path.getsize(dst)
    raise RuntimeError(f"Could not get under {human(limit)}")


def fit_audio(src, ext_in, limit, dst, progress, token):
    dur, codecs, _, _ = E.probe(src)
    if not codecs.get("audio") or dur <= 0:
        raise RuntimeError("No audio track")
    if os.path.getsize(src) <= limit and os.path.splitext(dst)[1].lower() == "." + ext_in:
        E._ffmpeg([], src, ["-map", "0:a", "-vn", "-c", "copy"] + _NOMETA, dst, dur, progress, token)
        if os.path.getsize(dst) <= limit:
            return
    kbps = int(min(192, limit * 8 * 0.94 / dur / 1000))
    if kbps < 16:
        raise RuntimeError(f"Too long to fit {human(limit)} ({int(dur // 60)} min)")
    codec = "libmp3lame" if dst.lower().endswith(".mp3") else "aac"
    E._ffmpeg([], src, ["-map", "0:a:0", "-vn", "-c:a", codec, "-b:a", f"{kbps}k"] + _NOMETA, dst, dur,
              progress, token)
    if os.path.getsize(dst) > limit:
        raise RuntimeError(f"Could not get under {human(limit)}")


def media_action(src, ext_in, target, dst, opts, progress, token):
    video = ext_in in E.VIDEO
    limit = {"a:wa": WA_VIDEO_LIMIT, "a:discord": DISCORD_LIMIT, "a:email": EMAIL_LIMIT}.get(target)
    if target == "a:size":
        limit = int(opts["bytes"])
    if limit:
        if video:
            return fit_video(src, limit, dst, progress, token)
        return fit_audio(src, ext_in, limit, dst, progress, token)
    dur, codecs, _, _ = E.probe(src)
    if target == "a:strip":
        maps = ["-map", "0:v?", "-map", "0:a?", "-map", "0:s?"]
        return E._ffmpeg([], src, maps + ["-c", "copy"] + _NOMETA + ["-fflags", "+bitexact"], dst, dur,
                         progress, token)
    if not codecs.get("video"):
        raise RuntimeError("No video track")
    if target == "a:twitter":
        vf = E._scale_h(720)
    else:
        vf = ["-vf", {"a:rotr": "transpose=1", "a:rotl": "transpose=2", "a:rot180": "hflip,vflip"}[target]
              + "," + E.EVEN]
    E._ffmpeg([], src, ["-map", "0:v:0", "-map", "0:a?"] + vf + E._vcodec(23) +
              ["-c:a", "aac", "-b:a", "160k"] + (_NOMETA if target == "a:twitter" else []) +
              ["-movflags", "+faststart"], dst, dur, progress, token)


# ---------------- pdf ----------------
def _recompress_images(src, dst, max_side, quality, token):
    """Shrink the pictures inside a PDF. Text stays real text. Pictures with transparency are left alone."""
    import pypdfium2.raw as raw
    doc = E._open_pdf(src)
    try:
        for i in range(len(doc)):
            token.check()
            page = doc[i]
            try:
                changed = False
                for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=1):
                    try:
                        if raw.FPDFPageObj_HasTransparency(obj):
                            continue
                        old = len(obj.get_data(decode_simple=False))
                        if old < 20_000:
                            continue
                        w, h = obj.get_px_size()
                        if w * h > E.MAX_PIXELS:
                            continue
                        bm = obj.get_bitmap(render=False)
                        im = bm.to_pil()
                        if im.mode not in ("RGB", "L"):
                            im = im.convert("RGB")
                        data = io.BytesIO()
                        _long_side(im, max_side).save(data, "JPEG", quality=quality, optimize=True)
                        if data.tell() < old * 0.9:
                            data.seek(0)
                            obj.load_jpeg(data, pages=[page], inline=True)
                            changed = True
                    except Exception:
                        continue        # an odd picture is not worth failing the whole file
                if changed:
                    page.gen_content()
            finally:
                page.close()
        doc.save(dst)
    finally:
        doc.close()


def _rasterize(src, dst, dpi, quality, token):
    """Last resort for a size target: every page becomes a picture."""
    import pypdfium2 as pdfium
    doc = E._open_pdf(src)
    new = pdfium.PdfDocument.new()
    try:
        if len(doc) > E.PDF_MAX_PAGES:
            raise E.BadInput("Too many pages")
        for i in range(len(doc)):
            token.check()
            page = doc[i]
            try:
                w, h = page.get_size()
                im = page.render(scale=E.pdf_dpi(w, h, dpi) / 72).to_pil().convert("RGB")
            finally:
                page.close()
            data = io.BytesIO()
            im.save(data, "JPEG", quality=quality, optimize=True)
            data.seek(0)
            out = new.new_page(w, h)
            img = pdfium.PdfImage.new(new)
            img.load_jpeg(data, inline=True)
            img.set_matrix(pdfium.PdfMatrix().scale(w, h))
            out.insert_obj(img)
            out.gen_content()
            out.close()
        new.save(dst)
    finally:
        new.close()
        doc.close()


def fit_pdf(src, limit, dst, progress, token):
    if os.path.getsize(src) <= limit:
        shutil.copyfile(src, dst)
        return
    steps = [(_recompress_images, 2000, 80), (_recompress_images, 1600, 70), (_recompress_images, 1100, 55),
             (_rasterize, 120, 70), (_rasterize, 96, 60), (_rasterize, 72, 45), (_rasterize, 55, 35)]
    for n, (fn, a, q) in enumerate(steps):
        fn(src, dst, a, q, token)
        progress((n + 1) / len(steps))
        if os.path.getsize(dst) <= limit:
            if fn is _rasterize:
                token.note("Pages became pictures to fit the size")
            return
    raise E.BadInput(f"Can't get this PDF under {human(limit)}")


def without_details(src, dst, token, turn=0):
    """Copy the pages into a fresh PDF, which has no author, title or other document details. Filled-in form
    fields are printed onto the page first so their text isn't lost. `turn` rotates every page."""
    import pypdfium2 as pdfium
    doc = E._open_pdf(src)
    new = pdfium.PdfDocument.new()
    try:
        if doc.get_formtype():
            doc.init_forms()
            for i in range(len(doc)):
                token.check()
                page = doc[i]
                page.flatten()
                page.close()
        new.import_pages(doc)
        if turn:
            for i in range(len(new)):
                token.check()
                page = new[i]
                page.set_rotation((page.get_rotation() + turn) % 360)
                page.close()
        new.save(dst)
    finally:
        new.close()
        doc.close()


def pdf_action(src, target, dst, opts, progress, token, created):
    """Returns the main result when it is not `dst` (a folder of single pages)."""
    import pypdfium2 as pdfium
    with E._PDFIUM_LOCK:
        if target in ("a:wa", "a:discord", "a:email", "a:size"):
            limit = {"a:wa": WA_FILE_LIMIT, "a:discord": DISCORD_LIMIT, "a:email": EMAIL_LIMIT}.get(target)
            with tempfile.TemporaryDirectory(prefix="hc-", ignore_cleanup_errors=True) as tmp:
                clean = os.path.join(tmp, "clean.pdf")
                without_details(src, clean, token)
                fit_pdf(clean, limit or int(opts["bytes"]), dst, progress, token)
            return None
        if target in ROTATE:
            without_details(src, dst, token, {"a:rotr": 90, "a:rotl": 270, "a:rot180": 180}[target])
            return None
        if target == "a:small":
            _recompress_images(src, dst, 1600, 70, token)
            if os.path.getsize(dst) >= os.path.getsize(src) * 0.95:
                raise E.BadInput("Already about as small as it gets")
            return None
        doc = E._open_pdf(src)
        try:
            if target == "a:split":
                n = min(len(doc), E.PDF_MAX_PAGES)
                if n < 2:
                    raise E.BadInput("This PDF has only one page")
                if len(doc) > n:
                    token.lose(f"Only the first {n} of {len(doc)} pages were split")
                parent = os.path.dirname(dst)
                os.remove(dst)
                created.remove(dst)
                stem = os.path.splitext(os.path.basename(src))[0]
                folder = E.reserve_folder(parent, stem, created)
                width = max(2, len(str(n)))
                for i in range(n):
                    token.check()
                    one = pdfium.PdfDocument.new()
                    try:
                        one.import_pages(doc, [i])
                        one.save(E.reserve_output(folder, f"{stem}_p{i + 1:0{width}d}", "pdf", created))
                    finally:
                        one.close()
                    progress((i + 1) / n)
                created.remove(folder)
                created.insert(0, folder)
                return folder
            # a:pages and a:strip both copy pages into a fresh document, which carries no author/title data
            pages = parse_pages(opts.get("pages", ""), len(doc)) if target == "a:pages" else None
            new = pdfium.PdfDocument.new()
            try:
                new.import_pages(doc, pages)
                new.save(dst)
            finally:
                new.close()
            return None
        finally:
            doc.close()


def run(src, ext_in, target, dst, opts, progress, token, created):
    if target == "a:size":
        n = opts.get("bytes")
        if not isinstance(n, int) or not SIZE_MIN <= n <= SIZE_MAX:
            raise E.BadInput("Pick a size first")
    if ext_in == "pdf":
        return pdf_action(src, target, dst, opts, progress, token, created)
    if ext_in in E.VIDEO | E.AUDIO:
        media_action(src, ext_in, target, dst, opts, progress, token)
    else:
        image_action(src, ext_in, target, dst, opts, token)
    return None


# ---------------- inspect ----------------
def _date(path):
    return time.strftime("%d %b %Y, %H:%M", time.localtime(os.path.getmtime(path)))


def inspect(path):
    """Up to six (label, value) rows about a file. Reads headers only; never raises."""
    ext = os.path.splitext(path)[1].lower().lstrip(".")
    rows = []
    try:
        rows.append(("Size", f"{human(os.path.getsize(path))}  ({os.path.getsize(path):,} bytes)"))
        if ext in E.IMAGE:
            Image = E._pil()
            if ext in ("heic", "heif"):
                E._heif()
            with Image.open(path) as im:
                rows.append(("Dimensions", f"{im.width} × {im.height}"))
                rows.append(("Type", f"{im.format}, {im.mode}"))
                exif = im.getexif()
                cam = " ".join(str(exif.get(t, "")).strip("\x00 ") for t in (271, 272)).strip()
                if cam:
                    rows.append(("Camera", cam[:34]))
                rows.append(("Location", "Saved in this photo" if exif.get_ifd(0x8825) else "None found"))
        elif ext in E.VIDEO | E.AUDIO:
            dur, codecs, h, _ = E.probe(path)
            if dur:
                rows.append(("Length", E.fmt_time(dur)))
            if codecs.get("video") and h:
                rows.append(("Height", f"{h} px"))
            rows.append(("Codecs", ", ".join(v for k, v in codecs.items() if k in ("video", "audio")) or "unknown"))
            if dur:
                rows.append(("Bitrate", f"{os.path.getsize(path) * 8 / dur / 1000:,.0f} kbit/s"))
        elif ext == "pdf":
            with E._PDFIUM_LOCK:
                doc = E._open_pdf(path)
                try:
                    rows.append(("Pages", str(len(doc))))
                    w, h = doc[0].get_size()
                    rows.append(("Page size", f"{w / 72 * 25.4:.0f} × {h / 72 * 25.4:.0f} mm"))
                    author = doc.get_metadata_value("Author")
                    if author:
                        rows.append(("Author", author[:34]))
                finally:
                    doc.close()
        rows.append(("Changed", _date(path)))
    except Exception as e:
        rows.append(("Details", (str(e) or "not readable")[:34]))
    return rows[:6]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
