# Changelog

## 1.1.2
A security and bug-fix release. Everyone on 1.1.1 or older should update.

**New**
- Recaster can tell you when a new version is out, with a short list of what changed. It is off until you turn it on (Welcome window or Settings). Converting stays 100% offline.
- After an update, a small window shows what's new.

**Security**
- Linked pictures written in unusual but valid ways (a `>` in the address, or UTF-16 text inside the file) no longer make Word go online during a conversion. More disguises are blocked as well: fields split into pieces or written as character codes, single-quoted OpenDocument links, and RTF link fields.

**Your files**
- Converting a video to MP4 or MOV doesn't copy its subtitles. Recaster now says so and keeps the original, even with "Move original to the Recycle Bin" on.

**Fixes**
- `1,500 MB` is read as 1500 MB, not 1.5 MB.
- Times just under a full minute no longer show as `0:60.00`.
- The Welcome window is no longer squashed on smaller screens.

## 1.1.1
A security and bug-fix release. Everyone on 1.1.0 or older should update.

**Security**
- Documents can no longer make your PC go online: web formulas in CSV and Excel files, linked pictures and templates in Office files, and web pictures in Markdown/HTML are never loaded.
- A Markdown file can no longer copy other files from your PC into its PDF. LaTeX is no longer used; PDFs from Markdown/HTML are made with Word (or Typst).
- A web page renamed to `.doc`, `.docx` or `.xlsx` is refused.

**Your files**
- Fixed: a GIF with `%d` in its name could overwrite another file when converted to PNG or WebP.
- Fixed: with file extensions hidden, hovering could pick a different file with the same name.
- "Move original to the Recycle Bin" now keeps the original whenever the new file doesn't hold everything (for example video to MP3, or only the first frame).
- Shared, resized-to-fit and rotated PDFs no longer carry the author and title.

**Conversions**
- Excel to CSV keeps every language (UTF-8), and saves one file per sheet.
- CSV to Excel keeps accents, leading zeros, long numbers and text that looks like a date.
- Phone photos convert the right way up.
- Animations and multi-page TIFFs keep all their frames where the format allows; otherwise Recaster says so.
- 16-bit pictures no longer come out white; transparency survives WebP.
- Markdown/HTML to Word, PDF, EPUB or ODT includes the pictures that sit beside the file.
- MP4 with subtitles converts to MKV. Very small videos convert on PCs with an NVIDIA card.
- PDFs over 500 pages say that only the first 500 were done. A scanned PDF to TXT says there is no text.
- Cancelling a document conversion stops everything it started.
- Error messages are written in plain words. The Info tab shows the "Changed" date.

## 1.1.0
- **New popup with tabs:** Most used, Convert, Share, Edit, Info. It opens on what you use most, and no tab has more than a handful of buttons.
- **Share presets** for WhatsApp, Discord (under 19 MB), Twitter, email, square post and WebP. The result is put on the clipboard, ready for Ctrl+V, with location and camera details removed.
- **Under a size…** makes a picture, video, audio file or PDF fit a limit you pick (for upload forms).
- **PDF tools:** compress, pick pages, split into single pages, rotate.
- **Image tools:** resize and rotate. **Remove metadata** for pictures, video, audio and PDF (JPEG, video and audio without re-encoding).
- **Info tab:** size, dimensions, length, pages, saved location, and Copy SHA-256.
- WhatsApp limit for video raised from 16 MB to 63 MB.
- Fixed: with Windows in light mode, the first popup could show unreadable text.

## 1.0.0
- A PDF with 5 or more pages converted to PNG/JPG is saved in a new folder named after the file (`report`, then `report (1)`, ...) instead of loose files; Show in folder opens it. Shorter PDFs behave as before.
- The done card now stays 0.75 s shorter (3 s, or 4.5 s after an error).
- Named Recaster. New "Frame + Shift" icon; graphite look with green for progress/success and red for cancel/errors; follows the Windows light/dark theme.
- Quick picks (Shift+1..9), size saved (`48.2 MB → 6.1 MB`), time-left estimate, optional "move original to the Recycle Bin" setting (off by default).
- First public release: Shift-hover popup for File Explorer and the Desktop with image, video, audio, document, PDF and data conversions and actions.
- Multi-selection, trim, optional right-click "Convert to" menu, tray menu, settings, welcome window.
- Fully offline, no telemetry. PDF handling via pypdfium2 (replaced PyMuPDF), so the project is MIT licensed.
- Per-user installer (no admin), portable zip, bundled FFmpeg, offline Friendly and Technical guides (PDF).
