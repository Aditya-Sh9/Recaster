"""Measure Recaster on generated files and print the numbers used in the README.

    python tools\\benchmark.py            conversions + popup latency
    python tools\\benchmark.py --idle EXE  also start EXE and measure idle memory / CPU for 60 s

Nothing of yours is read: every input is generated in a temporary folder and deleted afterwards.
"""
import os, sys, time, shutil, tempfile, statistics, subprocess, json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
work = tempfile.mkdtemp(prefix="rc-bench-")
os.environ["LOCALAPPDATA"] = os.path.join(work, "appdata")
os.makedirs(os.environ["LOCALAPPDATA"])

import engine  # noqa: E402
import extras  # noqa: E402
import jobs    # noqa: E402
from PIL import Image  # noqa: E402

R = {}


def photo(path, w, h, quality=92):
    """A photo-like picture: smooth gradients plus grain."""
    g = Image.linear_gradient("L").resize((w, h))
    base = Image.merge("RGB", (g, g.transpose(Image.Transpose.FLIP_TOP_BOTTOM), Image.radial_gradient("L").resize((w, h))))
    grain = Image.effect_noise((w, h), 14).convert("RGB")
    Image.blend(base, grain, 0.25).save(path, quality=quality)
    return path


def timed(fn, repeat=5):
    times, out = [], None
    for _ in range(repeat):
        t = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t)
    return statistics.median(times), out


def mb(p):
    return os.path.getsize(p) / 1e6


def popup_latency(n=2000):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import Qt, QPoint
    app = QApplication.instance() or QApplication([])
    import ui
    p = ui.Popup()
    p.setAttribute(Qt.WA_DontShowOnScreen)
    p._animate_in = p.show
    cases = []
    for ext in ("png", "mp4", "pdf", "mp3", "jpg"):
        t, a = engine.targets_for(ext), engine.actions_for(ext)
        cases.append((f"C:\\bench\\file.{ext}", t, a, extras.top_defaults(ext, t)[:4]))
    times = []
    for i in range(n):
        path, t, a, top = cases[i % len(cases)]
        s = time.perf_counter()
        p.show_for(path, [path], t, a, QPoint(200, 200), "2.4 MB", None, top)
        times.append((time.perf_counter() - s) * 1000)
        p.hide()
        if i % 50 == 0:
            app.processEvents()
    times.sort()
    R["popup_ms_median"] = round(statistics.median(times), 2)
    R["popup_ms_p95"] = round(times[int(len(times) * .95)], 2)
    R["popup_samples"] = n


def conversions():
    big = photo(os.path.join(work, "photo12mp.jpg"), 4000, 3000)
    R["photo_input_mb"] = round(mb(big), 1)
    for key, target, opts in [("jpg_to_webp_s", "webp", None), ("share_whatsapp_s", "a:wa", None),
                              ("under_200kb_s", "a:size", {"bytes": 200_000}), ("strip_s", "a:strip", None)]:
        sec, out = timed(lambda: engine.convert(big, target, opts=opts)[0])
        R[key] = round(sec, 2)
        R[key.replace("_s", "_out_kb")] = round(os.path.getsize(out) / 1000)

    batch = os.path.join(work, "batch")
    os.makedirs(batch)
    first = photo(os.path.join(batch, "p000.jpg"), 1920, 1080)
    for i in range(1, 100):
        shutil.copy(first, os.path.join(batch, f"p{i:03d}.jpg"))
    finished = []
    jm = jobs.JobManager(lambda b: None, finished.append, lambda: {"light": 4, "media": 1, "office": 1})
    t = time.perf_counter()
    jm.submit([(os.path.join(batch, f"p{i:03d}.jpg"), "webp", {}) for i in range(100)])
    while not finished:
        time.sleep(0.01)
    R["batch_100_images_s"] = round(time.perf_counter() - t, 1)
    R["batch_ok"] = finished[0].ok
    jm.shutdown()

    pages = [Image.open(photo(os.path.join(work, f"pg{i}.jpg"), 1700, 2200)) for i in range(10)]
    pdf = os.path.join(work, "scan.pdf")
    pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=200, quality=95)
    R["pdf_input_mb"] = round(mb(pdf), 1)
    sec, out = timed(lambda: engine.convert(pdf, "a:small")[0], 3)
    R["pdf_compress_s"], R["pdf_compress_out_mb"] = round(sec, 2), round(mb(out), 1)
    R["pdf_compress_saved_pct"] = round(100 * (1 - mb(out) / mb(pdf)))
    sec, _ = timed(lambda: engine.convert(pdf, "jpg")[0], 3)
    R["pdf_10_pages_to_jpg_s"] = round(sec, 2)

    video = os.path.join(work, "video.mp4")
    subprocess.run([engine.find_exe("ffmpeg"), "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=60",
                    "-f", "lavfi", "-i", "sine=d=60", "-c:v", "libx264", "-preset", "veryfast", "-b:v", "8M",
                    "-c:a", "aac", "-shortest", video], check=True)
    R["video_input_mb"] = round(mb(video), 1)
    R["nvenc"] = engine.has_nvenc()
    sec, out = timed(lambda: engine.convert(video, "a:discord")[0], 1)
    R["video_discord_s"], R["video_discord_out_mb"] = round(sec, 1), round(mb(out), 1)
    R["video_discord_x_realtime"] = round(60 / sec, 1)
    sec, _ = timed(lambda: engine.convert(video, "mkv")[0], 3)
    R["video_remux_s"] = round(sec, 2)


def idle(exe, seconds=60):
    import psutil
    env = dict(os.environ)
    state = os.path.join(env["LOCALAPPDATA"], "Recaster")
    os.makedirs(state, exist_ok=True)
    import common
    with open(os.path.join(state, "state.json"), "w") as f:
        json.dump({"welcomed": common.VERSION}, f)
    proc = subprocess.Popen([exe], env=env)
    try:
        time.sleep(20)
        p = psutil.Process(proc.pid)
        before = sum(p.cpu_times()[:2])
        time.sleep(seconds)
        after = sum(p.cpu_times()[:2])
        m = p.memory_info()
        R["idle_working_set_mb"] = round(m.rss / 1048576)
        R["idle_private_mb"] = round(getattr(m, "private", m.vms) / 1048576)
        R["idle_cpu_pct_of_one_core"] = round(100 * (after - before) / seconds, 2)
        R["idle_cpu_pct_of_machine"] = round(100 * (after - before) / seconds / os.cpu_count(), 2)
        R["threads"] = p.num_threads()
    finally:
        subprocess.run([exe, "--quit"], env=env, timeout=30)
        try:
            proc.wait(15)
        except subprocess.TimeoutExpired:
            proc.kill()


def counts():
    exts = set(engine._BASE) | set(engine.PANDOC_IN)
    R["input_formats"] = len(exts)
    R["conversion_routes"] = sum(len(engine.targets_for(e)) for e in exts)


if __name__ == "__main__":
    try:
        if "--idle-only" not in sys.argv:
            counts()
            popup_latency()
            conversions()
        if "--idle" in sys.argv:
            idle(os.path.abspath(sys.argv[sys.argv.index("--idle") + 1]))
        print(json.dumps(R, indent=1))
    finally:
        shutil.rmtree(work, ignore_errors=True)
