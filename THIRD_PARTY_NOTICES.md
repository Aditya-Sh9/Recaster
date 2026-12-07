# Third-party notices

Recaster's own source code is licensed under the MIT licence (see `LICENSE`).
The **binary releases** (installer and portable zip) also contain the third-party components below, each under its
own licence. Full licence texts are in the `licenses/` folder next to `Recaster.exe` (and in the repository).
Licences were taken from each package's installed metadata (`*.dist-info`), not guessed.

| Component | Version | Licence | How it is used | Licence text |
|---|---|---|---|---|
| Qt 6 via **PySide6-Essentials / shiboken6** | 6.12.0 | LGPL-3.0-only (or GPL-2.0/3.0) | in-process GUI, dynamically linked | `LGPL-3.0.txt`, `GPL-3.0.txt` |
| **Pillow** | 12.3.0 | MIT-CMU (HPND-style) + bundled libs | in-process picture conversion | `Pillow-LICENSE.txt` |
| **pillow-heif** | 1.8.1 | BSD-3-Clause (source). Binary wheel: GPL-2.0 because it bundles **x265** (GPL-2.0), **libheif** and **libde265** (LGPL-3.0), MinGW runtime (GPL-3.0 with GCC exception) | in-process HEIC/HEIF reading | `pillow-heif-LICENSE.txt`, `pillow-heif-LICENSES_bundled.txt`, `GPL-2.0.txt`, `LGPL-3.0.txt` |
| **pypdfium2** + **PDFium** | 5.15.2 | Apache-2.0 / BSD-3-Clause; PDFium BSD-3-Clause with its dependencies (FreeType, libjpeg-turbo, OpenJPEG, libpng, zlib, lcms, …) | in-process PDF rendering / text | `pypdfium2-Apache-2.0.txt`, `pypdfium2-BSD-3-Clause.txt`, `PDFium-and-dependencies.txt` |
| **pywin32** | 312 | PSF | named pipe, COM, shell | `pywin32-License.txt` |
| **comtypes** | 1.5.0 | MIT | UI Automation COM calls | `comtypes-LICENSE.txt` |
| **uiautomation** | 2.0.29 | Apache-2.0 | UI Automation type library | `uiautomation-LICENSE.txt` |
| **CPython** runtime | 3.10 | PSF-2.0 | interpreter embedded by PyInstaller | `Python-LICENSE.txt` |
| **PyInstaller** bootloader | 6.22.3 | GPL-2.0-or-later **with the bootloader exception** (allows any licence for the bundled app) | starts the app | `PyInstaller-COPYING.txt` |
| **FFmpeg** (`ffmpeg.exe`, `ffprobe.exe` in `bin\`) | release builds: 9.1 "essentials" build from gyan.dev | **GPL-3.0-or-later** (built with `--enable-gpl --enable-version3`) | separate programs started with argument lists; not linked | `licenses/FFmpeg/` (licence, build readme, `BUILD-INFO.txt` with configure flags) |
| **Inno Setup** (installer only) | 6.x | Inno Setup licence (permissive) | creates/runs `Recaster-Setup.exe` | `InnoSetup-license.txt` |

Optional, **not bundled**:

| Component | Licence | Notes |
|---|---|---|
| **Pandoc** | GPL-2.0-or-later | Installed only if you click *Settings → Install document formats (Pandoc)* (via winget) or install it yourself. Run as a separate program with `--sandbox`. |
| **Microsoft Office** | proprietary | Used through COM only if already installed on the PC. |

## What this means for the binary release

* **Qt (LGPL-3.0):** the release is a PyInstaller *one-folder* build. The Qt and PySide6 libraries are separate
  DLL/PYD files in `_internal\PySide6\`, so users can replace them with their own builds (relinking), as the LGPL
  requires. Qt source: <https://download.qt.io/official_releases/qt/>, PySide6 source: <https://code.qt.io/cgit/pyside/pyside-setup.git/>.
* **FFmpeg (GPL-3.0):** shipped unmodified as separate executables (aggregation). Corresponding source: the FFmpeg
  commit named in `licenses/FFmpeg/README.txt` (<https://github.com/FFmpeg/FFmpeg>); build scripts and sources of the
  bundled libraries: <https://www.gyan.dev/ffmpeg/builds/>. You can swap in any other FFmpeg build (e.g. an LGPL
  build from <https://github.com/BtbN/FFmpeg-Builds>) by replacing the two files in `bin\`.
* **x265 via pillow-heif (GPL-2.0):** pillow-heif's Windows wheel links x265 into libheif, which Recaster loads
  in-process to read HEIC photos. Distributing the binary release therefore also follows the GPL-2.0 terms for those
  libraries; Recaster's MIT-licensed source is GPL-compatible and fully available. Sources:
  <https://github.com/bigcat88/pillow_heif>, <https://github.com/strukturag/libheif>,
  <https://github.com/strukturag/libde265>, <https://bitbucket.org/multicoreware/x265_git>.
  A build without pillow-heif (remove it from `requirements.txt`) simply has no HEIC input.
* **PDF:** Recaster originally used PyMuPDF (AGPL-3.0). It was replaced by pypdfium2 (Apache-2.0/BSD-3-Clause)
  so that the project itself can be MIT licensed.
