<p align="center"><img src="docs/assets/recaster-icon.svg" alt="" width="72"></p>

<p align="center"><img src="docs/assets/hero.svg" alt="Recaster" width="760"></p>

<p align="center">
<img alt="version" src="https://img.shields.io/badge/version-1.1.2-1c1c20">
<img alt="platform" src="https://img.shields.io/badge/platform-Windows%2010%2F11-0078d4">
<img alt="licence" src="https://img.shields.io/badge/licence-MIT-green">
<img alt="100% offline conversions" src="https://img.shields.io/badge/conversions-100%25%20offline-orange">
</p>

# Recaster

A Windows tray app. Hold **Shift** over a file in File Explorer or on the Desktop and a small popup lets you
convert it, shrink it for sharing, edit it or inspect it. The result is saved next to the original under a new name.
Existing files are never overwritten. Everything runs on your PC.

**Website and download page:** https://getrecaster.vercel.app

## What's new in 1.1
- **New-version notice** (1.1.2, optional): a short list of changes when an update is out. Off until you turn it on.
- **Tabbed popup**: Most used, Convert, Share, Edit, Info.
- **One-click sharing** for WhatsApp, Discord, Twitter, email: sized to fit, metadata removed, copied to the clipboard.
- **Under a size…** for upload forms, plus **compress, split and pick pages** for PDFs.

<p align="center"><img src="docs/assets/mock-hover.svg" alt="Holding Shift over a video shows the Recaster popup" width="760"></p>

## Performance

| | |
|---|---|
| Idle memory | **73 MB** (37 MB private) |
| Idle CPU | **0.2%** of one core |
| Popup build time | **0.34 ms** median, 0.47 ms p95 (2,000 runs) |
| 12 MP photo → WhatsApp-ready copy | **0.16 s** |
| 100 photos (1080p) → WebP | **11.9 s** (about 8 per second) |
| 1-minute 1080p video, 60.6 MB → 17.7 MB for Discord | **3.8 s** (16× real time) |
| 10-page scanned PDF, 10.9 MB → 0.6 MB | **0.7 s** (95% smaller) |
| Formats | **44** input types, **231** conversion routes |
| Unit tests | **303**, plus 30 tests that run real conversions |

Measured on a Ryzen 7 8745HX with an RTX 5060 Laptop GPU, Windows 11, on generated test files. Document formats need
Microsoft Office or Pandoc. Run it yourself: `python tools\benchmark.py` (add `--idle dist\Recaster\Recaster.exe`
after a build for the memory and CPU figures).

## Features
| Tab | What's in it |
|---|---|
| **Most used** | The four things you pick most for that file type |
| **Convert** | Pictures (incl. HEIC), video, audio, PDF, Office documents (via your installed Office), Markdown/HTML/EPUB (via Pandoc; PDF from these needs Word or Typst) |
| **Share** | WhatsApp, Discord (under 19 MB), Twitter, Email, Square post, WebP. Copied to the clipboard |
| **Edit** | Trim, compress, resize, rotate, remove metadata, make it fit under a size, compress / split / pick PDF pages |
| **Info** | Size, dimensions, length, pages, saved location, SHA-256 |

Also: number keys 1 to 9 press the buttons, many selected files at once with progress and Cancel, an optional
right-click "Convert to..." menu, light and dark theme following Windows.

## Quick install
1. **Installer**: download `Recaster-Setup.exe` from [Releases](../../releases) or from the [download page](https://getrecaster.vercel.app). Per-user, no admin rights.
2. **Portable**: download `Recaster-portable.zip`, unzip anywhere, run `Recaster.exe`.
3. **From source**: install Python 3.10, `pip install -r requirements.txt`, then run `tools\Run-Recaster.bat`
   (or `pythonw src\app.py`). ffmpeg/ffprobe must be next to the app (`bin\`) or on `PATH`.

## How it works
1. A background tray process watches for the Shift key.
2. On Shift it asks Windows UI Automation which Explorer/Desktop item is under the cursor (no files are opened).
3. It shows the popup with the tabs that file type supports.
4. A click runs the job in a worker (Pillow, pypdfium2, ffmpeg, pandoc or Office) with a safe, allow-listed command.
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
Conversions are 100% offline: your files never leave your PC. No telemetry, no analytics, no accounts.
Recaster can tell you when a new version is out, but only if you switch that on. Then it reads one small file from its
website once a day and sends nothing about you or your files (like any website, the site sees your IP address). Logs contain no file contents, only extensions unless debug is on.
Settings are in `%LOCALAPPDATA%\Recaster`. The only registry writes are per-user `HKCU` keys for the optional
right-click menu and autostart. Debug logging: set `RECASTER_DEBUG=1`.

## Project layout
```
src\         the app (Python): app.py entry point, tray.py, ui.py, engine.py, locate.py, jobs.py, ipc.py, ...
tests\       unit tests and real-conversion tests (python -m pytest tests)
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
