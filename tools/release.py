"""Post-PyInstaller release step (called by build.bat).

  python tools/release.py [FFMPEG_DIR]

1. Copies docs (PDF + offline HTML), LICENSE, THIRD_PARTY_NOTICES.md and licenses/ into dist/Recaster.
2. Copies ffmpeg.exe + ffprobe.exe from FFMPEG_DIR (or %HC_FFMPEG_DIR%) into dist/Recaster/bin, with the
   FFmpeg build's licence/readme. Nothing is downloaded; without a folder the build simply has no bundled FFmpeg.
3. Privacy check: scans every built file (including the compressed Python archive inside the exe) for the build
   machine's user name and profile path and fails if found.
4. Builds dist/release/Recaster-portable.zip and Recaster-Setup.exe (Inno Setup), whats-new.json, then SHA256SUMS.txt.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import common  # noqa: E402
import updates  # noqa: E402

APPDIR = os.path.join(ROOT, "dist", "Recaster")
REL = os.path.join(ROOT, "dist", "release")


def copy_payload():
    d = os.path.join(APPDIR, "docs")
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    for name in common.DOCS.values():
        for ext in ("pdf",):
            shutil.copy2(os.path.join(ROOT, "docs", name + "." + ext), d)
        html = os.path.join(ROOT, "docs", "html", name + ".html")
        if os.path.isfile(html):
            os.makedirs(os.path.join(d, "html"), exist_ok=True)
            shutil.copy2(html, os.path.join(d, "html"))
    for f in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(os.path.join(ROOT, f), APPDIR)
    lic = os.path.join(APPDIR, "licenses")
    shutil.rmtree(lic, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "licenses"), lic)


def copy_ffmpeg(src):
    bindir = os.path.join(APPDIR, "bin")
    shutil.rmtree(bindir, ignore_errors=True)
    if not src:
        print("NOTE: no FFmpeg folder given: the build will use ffmpeg/ffprobe from PATH on the user's PC.")
        return None
    src = os.path.abspath(os.path.expandvars(src))
    exes = [os.path.join(src, n) for n in ("ffmpeg.exe", "ffprobe.exe")]
    if not all(os.path.isfile(e) for e in exes):
        raise SystemExit(f"ffmpeg.exe and ffprobe.exe not found in {src}")
    os.makedirs(bindir)
    for e in exes:
        shutil.copy2(e, bindir)
    out = subprocess.run([exes[0], "-hide_banner", "-version"], capture_output=True, text=True, timeout=30).stdout
    gpl = "--enable-gpl" in out
    v3 = "--enable-version3" in out
    lic_name = ("GPL-3.0-or-later" if v3 else "GPL-2.0-or-later") if gpl else ("LGPL-3.0-or-later" if v3 else "LGPL-2.1-or-later")
    fl = os.path.join(APPDIR, "licenses", "FFmpeg")
    os.makedirs(fl, exist_ok=True)
    for extra in ("LICENSE", "LICENSE.txt", "README.txt"):
        p = os.path.join(os.path.dirname(src), extra)
        if os.path.isfile(p):
            shutil.copy2(p, os.path.join(fl, extra))
    with open(os.path.join(fl, "BUILD-INFO.txt"), "w", encoding="utf-8") as f:
        f.write("FFmpeg binaries bundled in bin\\ (run as separate programs; not linked into Recaster).\n"
                f"Licence of this build: {lic_name} (from its configure flags below).\n"
                "Source code: https://ffmpeg.org/download.html and https://github.com/FFmpeg/FFmpeg\n"
                "Windows builds: https://www.gyan.dev/ffmpeg/builds/ or https://github.com/BtbN/FFmpeg-Builds\n"
                "The exact source commit of this build is named in README.txt (if present) / the version line.\n\n")
        f.write("\n".join(out.splitlines()[:3]) + "\n")
    print(f"bundled FFmpeg ({lic_name}): {out.splitlines()[0] if out else '?'}")
    return lic_name


def privacy_scan():
    """Fail if the build machine's user name / profile path is embedded anywhere in the app folder."""
    user = os.environ.get("USERNAME", "")
    needles = {s.lower().encode(enc) for s in (user, os.environ.get("USERPROFILE", "")) if len(s) >= 4
               for enc in ("utf-8", "utf-16-le")}
    hits = []
    scanned = [0]

    def check(blob, where):
        low = blob.lower()
        if any(n in low for n in needles):
            hits.append(where)

    for path in glob.glob(os.path.join(APPDIR, "**", "*"), recursive=True):
        if not os.path.isfile(path) or os.sep + "bin" + os.sep in path:
            continue
        with open(path, "rb") as f:
            check(f.read(), os.path.relpath(path, APPDIR))
    # The Python modules live zlib-compressed in the PYZ archive appended to the exe: look inside too.
    try:
        from PyInstaller.archive.readers import CArchiveReader, ZlibArchiveReader
        car = CArchiveReader(os.path.join(APPDIR, "Recaster.exe"))
        for name in car.toc:
            data = car.extract(name)
            if name.endswith(".pyz") or name == "PYZ-00.pyz" or (data[:4] == b"PYZ\0"):
                tmp = os.path.join(ROOT, "build", "_pyz_scan.pyz")
                with open(tmp, "wb") as f:
                    f.write(data)
                pyz = ZlibArchiveReader(tmp)
                for mod in pyz.toc:
                    blob = pyz.extract(mod, raw=True)
                    if not blob:
                        continue
                    try:
                        blob = zlib.decompress(blob)
                    except zlib.error:
                        pass
                    check(bytes(blob), f"PYZ:{mod}")
                    scanned[0] += 1
                del pyz
                os.remove(tmp)
            else:
                check(data if isinstance(data, bytes) else b"", f"CArchive:{name}")
    except Exception as e:  # never silently claim "clean"
        print("WARNING: could not scan the embedded Python archive:", e)
        hits.append("(PYZ not scanned)")
    if not scanned[0]:
        hits.append("(no PYZ modules scanned)")
    if hits:
        raise SystemExit("PRIVACY CHECK FAILED, user name/path found in: " + ", ".join(hits[:20]))
    print("privacy check: no user name or profile path in the built files")


def make_zip():
    out = os.path.join(REL, "Recaster-portable.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in sorted(glob.glob(os.path.join(APPDIR, "**", "*"), recursive=True)):
            if os.path.isfile(path):
                z.write(path, os.path.join("Recaster", os.path.relpath(path, APPDIR)))
    return out


def find_iscc():
    for p in (os.path.expandvars(r"%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"),
              os.path.expandvars(r"%ProgramFiles%\Inno Setup 6\ISCC.exe")):
        if os.path.isfile(p):
            return p
    return shutil.which("ISCC.exe")


def make_installer():
    iscc = find_iscc()
    if not iscc:
        print("NOTE: Inno Setup 6 not found (winget install JRSoftware.InnoSetup): skipping the installer.")
        return None
    subprocess.run([iscc, "/Q", f"/DAppVersion={common.VERSION}", f"/DSourceDir={APPDIR}", f"/O{REL}",
                    os.path.join(ROOT, "installer", "Recaster.iss")], check=True)
    out = os.path.join(REL, "Recaster-Setup.exe")
    shutil.copy2(out, os.path.join(ROOT, "dist", "Recaster-Setup.exe"))
    return out


def sums(files):
    lines = []
    for f in files:
        h = hashlib.sha256()
        with open(f, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        lines.append(f"{h.hexdigest()}  {os.path.basename(f)}")
    with open(os.path.join(REL, "SHA256SUMS.txt"), "w", encoding="ascii", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print("\n".join(lines))


def main():
    if not os.path.isfile(os.path.join(APPDIR, "Recaster.exe")):
        raise SystemExit("dist/Recaster/Recaster.exe missing: run PyInstaller first (build.bat)")
    ff = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else os.environ.get("HC_FFMPEG_DIR", "")
    copy_payload()
    copy_ffmpeg(ff)
    privacy_scan()
    shutil.rmtree(REL, ignore_errors=True)
    os.makedirs(REL)
    files = [make_zip()]
    inst = make_installer()
    if inst:
        files.insert(0, inst)
    # What installed copies read when their "tell me about new versions" switch is on: put it on the website after every release.
    with open(os.path.join(REL, "whats-new.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(updates.WHATS_NEW, f, ensure_ascii=False, indent=1)
    sums(files)
    for f in files:
        print(f"{os.path.relpath(f, ROOT)}  {os.path.getsize(f) / 2 ** 20:.1f} MB")


if __name__ == "__main__":
    main()
