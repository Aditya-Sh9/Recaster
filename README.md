<p align="center"><img src="docs/assets/recaster-icon.svg" alt="" width="72"></p>

<p align="center"><img src="docs/assets/hero.svg" alt="Recaster" width="760"></p>

<p align="center">
<img alt="version" src="https://img.shields.io/badge/version-1.0.0-1c1c20">
<img alt="platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4">
<img alt="licence" src="https://img.shields.io/badge/licence-MIT-green">
<img alt="offline" src="https://img.shields.io/badge/network-offline%20only-orange">
</p>

# Recaster

A Windows tray app. Hold **Shift** over a file in File Explorer or on the Desktop and a small popup offers target
formats and actions. Click one and the result is saved next to the original under a new name. Existing files are
never overwritten. Everything runs on your PC.

**Website and download page:** https://getrecaster.vercel.app

## Features
- **Hover popup** with file name, size, a format badge and "Convert to" / "Actions" rows; tiny local thumbnails for pictures.
- **Quick picks**: press 1 to 9 for the format with that number. Shows time left on long jobs and the size saved when done.
- Follows the Windows **light or dark** theme. Optional setting to move the original to the Recycle Bin after a conversion (off by default).
- **Pictures** (incl. HEIC), **video**, **audio**, **documents** (Word/Excel/PowerPoint via your installed Office, pandoc for md/html/epub), **PDF** to PNG/JPG/TXT/DOCX, **data** files (csv/xlsx/json).
- **Video actions**: Trim (fast copy or precise), MP3 audio, Compress, WhatsApp (16 MB), Resize 1080p/720p/480p.
- **Multi-selection** batch conversion with progress and Cancel (partial outputs are deleted).
- Optional **right-click menu** ("Convert to..."), smart ordering of formats by what you pick most, tray notifications.
- Friendly and Technical guides bundled for offline reading.

## Quick install
1. **Installer**: download `Recaster-Setup.exe` from [Releases](../../releases) or from the [download page](https://getrecaster.vercel.app). Per-user, no admin rights.
2. **Portable**: download `Recaster-portable.zip`, unzip anywhere, run `Recaster.exe`.
3. **From source**: install Python 3.10, `pip install -r requirements.txt`, then run `tools\Run-Recaster.bat`
   (or `pythonw src\app.py`). ffmpeg/ffprobe must be next to the app (`bin\`) or on `PATH`.

## How it works
1. A background tray process watches for the Shift key.
2. On Shift it asks Windows UI Automation which Explorer/Desktop item is under the cursor (no files are opened).
3. It shows the popup with the formats that file type supports.
4. A click runs the conversion in a worker (Pillow, pypdfium2, ffmpeg, pandoc or Office) with a safe, allow-listed command.
5. The output is created atomically beside the original and the popup shows a check mark.

## Guides and diagrams
- [Friendly guide (PDF)](docs/Recaster-Friendly-Guide.pdf) - install, use, settings, FAQ.
- [Technical guide (PDF)](docs/Recaster-Technical-Guide.pdf) - architecture, security, data flow.
- Diagrams: [context](docs/diagrams/dfd-0-context.svg), [processes](docs/diagrams/dfd-1-processes.svg),
  [hover sequence](docs/diagrams/seq-hover.svg), [engines](docs/diagrams/pipeline-engines.svg),
  [right-click IPC](docs/diagrams/flow-rightclick-ipc.svg), [trust boundaries](docs/diagrams/trust-boundaries.svg).

## FAQ
**Windows SmartScreen warns about the installer.** The release is not code-signed (certificates cost money), so
Windows shows "Windows protected your PC". Click **More info** then **Run anyway**. You can verify the download first:
`certutil -hashfile Recaster-Setup.exe SHA256` and compare with `SHA256SUMS.txt` from the release.

**Does it need admin rights?** No. Everything goes to `%LOCALAPPDATA%` and `HKCU`.

**How do I start it with Windows / remove the right-click menu?** Tray icon menu, or the installer's autostart checkbox.

**Office conversions fail.** They use your installed Word/Excel/PowerPoint; without Office use pandoc-supported formats.

## Privacy
Fully offline: no telemetry, no analytics, no update checks (the "Check for updates" menu item only opens the
GitHub releases page in your browser). Logs contain no file contents, only extensions unless debug is on.
Settings are in `%LOCALAPPDATA%\Recaster`. The only registry writes are per-user `HKCU` keys for the optional
right-click menu and autostart. Debug logging: set `RECASTER_DEBUG=1`.

## Project layout
```
src\         the app (Python): app.py entry point, tray.py, ui.py, engine.py, locate.py, jobs.py, ipc.py, ...
tests\       pure-logic tests (python -m pytest tests)
tools\       build.bat, Run-Recaster.bat, release.py, doc and icon generators
assets\      Recaster.ico (generated from the drawn icon by tools\make_icon.py)
installer\   Inno Setup script
docs\        guides (PDF, offline HTML), their sources (src\), mock-ups and diagrams (assets\, diagrams\)
licenses\    licence texts of bundled components (see THIRD_PARTY_NOTICES.md)
```

## Building
```
pip install -r requirements.txt -r requirements-dev.txt
python tools\build_docs.py            # optional: regenerate the PDFs
tools\build.bat C:\path\to\ffmpeg\bin # folder with ffmpeg.exe and ffprobe.exe
```
Needs [Inno Setup 6](https://jrsoftware.org/isinfo.php) for the installer. Output is in `dist\release\`:
`Recaster-Setup.exe`, `Recaster-portable.zip`, `SHA256SUMS.txt`. The build scans the result for the build
machine's user name and path and fails if any is found.

## Contributing
See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) and [SECURITY.md](SECURITY.md).
Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## Licence
Recaster's source is [MIT](LICENSE). Third-party components and their licences are listed in
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and `licenses\`. The release bundles FFmpeg as separate programs;
its licence and source links are in `licenses\FFmpeg`.
