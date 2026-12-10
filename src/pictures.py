"""Image helpers shared by conversions and edits: 16-bit pictures, transparency, animations."""

ANIMATION_MAX_PIXELS = 400_000_000      # width x height x frames held in memory at once


def to_8bit(im):
    """16-bit greyscale scaled down properly. A plain convert() clips everything above 255 to white."""
    if not im.mode.startswith("I"):
        return im
    wide = im.convert("I")
    if (wide.getextrema()[1] or 0) > 255:
        wide = wide.point(lambda v: v * (1 / 256))
    return wide.convert("L")


def has_alpha(im):
    return im.mode in ("RGBA", "LA", "PA", "RGBa", "La") or "transparency" in im.info


def frame_count(im):
    return getattr(im, "n_frames", 1)


def frames(im, token, change=None):
    """-> (every frame as its own picture, each one's duration in ms). `change` edits each frame."""
    n = frame_count(im)
    if im.size[0] * im.size[1] * n > ANIMATION_MAX_PIXELS:
        import engine
        raise engine.BadInput("Animation too large")
    out, durations = [], []
    for i in range(n):
        token.check()
        im.seek(i)
        im.load()
        durations.append(int(im.info.get("duration", 100) or 100))
        f = to_8bit(im)
        f = f.convert("RGBA" if has_alpha(im) else "RGB")
        out.append(change(f) if change else f)
    return out, durations


def save_frames(pics, durations, dst, fmt, loop=0, **kw):
    """Save as an animation (GIF, WebP, PNG) or a multi-page file (TIFF, PDF)."""
    if fmt in ("GIF", "WEBP", "PNG"):
        kw.update(duration=durations, loop=loop)
    if fmt == "GIF":
        kw.update(disposal=2)
    pics[0].save(dst, fmt, save_all=True, append_images=pics[1:], **kw)
